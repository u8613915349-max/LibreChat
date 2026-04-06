from __future__ import annotations

import unittest

from services.param_compare_v2.extractors.web_extractor import extract_web_claims


class WebExtractorTestCase(unittest.TestCase):
    def _pairs(self, claims) -> set[tuple[str, str]]:
        return {(claim.raw_label, claim.raw_value) for claim in claims}

    def _claims_by_label(self, claims, label: str):
        return [claim for claim in claims if claim.raw_label == label]

    def test_technical_label_value_block_passes(self) -> None:
        html = """
        <section class="muszaki-adatok">
            <ul>
                <li>Teljesítmény: 800 W</li>
                <li>Feszültség: 230V / 50Hz</li>
            </ul>
        </section>
        """
        claims = extract_web_claims("sku-1", html)
        pairs = self._pairs(claims)

        self.assertIn(("Teljesítmény", "800 W"), pairs)
        self.assertIn(("Feszültség", "230V / 50Hz"), pairs)

    def test_technical_table_block_passes(self) -> None:
        html = """
        <div class="technical-data">
            <table>
                <tr><th>Súly</th><td>2 kg</td></tr>
                <tr><th>IP védettség</th><td>IP X4</td></tr>
            </table>
        </div>
        """
        claims = extract_web_claims("sku-1", html)
        pairs = self._pairs(claims)

        self.assertIn(("Súly", "2 kg"), pairs)
        self.assertIn(("IP védettség", "IP X4"), pairs)

    def test_marketing_block_is_rejected(self) -> None:
        html = """
        <section class="description">
            <h2>Miért válassza?</h2>
            <p>Kiemelkedő minőség és prémium élmény minden nap.</p>
        </section>
        """
        claims = extract_web_claims("sku-1", html)
        self.assertEqual(claims, [])

    def test_price_cart_block_is_rejected(self) -> None:
        html = """
        <div class="buy-box">
            <span>Ár: 129 990 Ft</span>
            <button>Kosárba</button>
            <button>Rendelés</button>
        </div>
        """
        claims = extract_web_claims("sku-1", html)
        self.assertEqual(claims, [])

    def test_manual_link_block_is_rejected(self) -> None:
        html = """
        <section class="documents">
            <a href="/manual.pdf">Használati útmutató</a>
            <span>PDF letöltés</span>
        </section>
        """
        claims = extract_web_claims("sku-1", html)
        self.assertEqual(claims, [])

    def test_navigation_and_related_blocks_are_rejected(self) -> None:
        html = """
        <nav class="breadcrumb"><a>Kezdőlap</a> / <a>Termékek</a></nav>
        <section class="related-products">
            <h3>Kapcsolódó termékek</h3>
            <ul><li>Ajánlott tartozék</li></ul>
        </section>
        """
        claims = extract_web_claims("sku-1", html)
        self.assertEqual(claims, [])

    def test_related_carousel_with_measurements_is_rejected(self) -> None:
        html = """
        <section id="ajanlataink" class="kapcsolodoCarousel">
            <ul>
                <li>Akkumulátor: 20V Li-Ion 1500 mAh</li>
                <li>Akkumulátor: 20V Li-Ion 2000 mAh</li>
            </ul>
        </section>
        """
        claims = extract_web_claims("sku-1", html)
        self.assertEqual(claims, [])

    def test_short_ui_text_alone_is_not_claim(self) -> None:
        html = """
        <div class="badges">
            <span>Új</span>
            <span>Akció</span>
            <span>Top</span>
        </div>
        """
        claims = extract_web_claims("sku-1", html)
        self.assertEqual(claims, [])

    def test_duplicate_web_param_is_deduplicated(self) -> None:
        html = """
        <section class="technical-data">
            <ul><li>Teljesítmény: 800 W</li></ul>
        </section>
        <div class="sticky-summary technical">
            <ul><li>Teljesítmény: 800 W</li></ul>
        </div>
        """
        claims = extract_web_claims("sku-1", html)
        power_claims = self._claims_by_label(claims, "Teljesítmény")
        self.assertEqual(len(power_claims), 1)

    def test_claim_metadata_contains_section_trace(self) -> None:
        html = """
        <section id="specs" class="muszaki-adatok">
            <ul><li>Súly: 2 kg</li></ul>
        </section>
        """
        claims = extract_web_claims("sku-1", html)
        self.assertEqual(len(claims), 1)
        extra = claims[0].extra

        self.assertIn("selector", extra)
        self.assertIn("section_confidence", extra)
        self.assertIn("source_text_snippet", extra)
        self.assertIn("extraction_path", extra)
        self.assertGreater(float(extra["section_confidence"]), 0.0)

    def test_regression_technical_block_passes_but_adjacent_prose_is_ignored(self) -> None:
        html = """
        <section class="muszaki-adatok">
            <table><tr><th>0-3100 f/perc</th><td>0-3100 f/perc</td></tr></table>
        </section>
        <section class="ismerteto">
            <p>Ez egy részletes termékleírás, amely bemutatja a használat élményét és előnyeit.</p>
        </section>
        """
        claims = extract_web_claims("sku-1", html)
        pairs = self._pairs(claims)

        self.assertIn(("0-3100 f/perc", "0-3100 f/perc"), pairs)
        self.assertEqual(len(claims), 1)

    def test_description_tab_with_duplicate_specs_is_ignored(self) -> None:
        html = """
        <div class="tab-content">
            <div id="parameterek" class="tab-pane fade">
                <div class="termektulajdonsag">
                    <ul><li>Zajszint - Lpa, Lwa, K (dB): 96,7/104,5/3</li></ul>
                </div>
            </div>
            <div id="leiras" class="tab-pane fade">
                <div class="hosszuleiras">
                    <ul>
                        <li>Zajszint Lpa: 95,8 dB(A)</li>
                        <li>Zajszint Lwa: 103,37 dB(A)</li>
                    </ul>
                </div>
            </div>
        </div>
        """

        claims = extract_web_claims("sku-2213", html)
        pairs = self._pairs(claims)

        self.assertIn(("Zajszint - Lpa, Lwa, K (dB)", "96,7/104,5/3"), pairs)
        self.assertNotIn(("Zajszint Lpa", "95,8 dB(A)"), pairs)
        self.assertNotIn(("Zajszint Lwa", "103,37 dB(A)"), pairs)

    def test_meta_description_becomes_free_text_claim_when_technical(self) -> None:
        html = """
        <html>
            <head>
                <meta name="description" content="A Hyundai HYD-728 ágaprító csillagkerekes önbehúzó mechanizmussal, 44 mm átmérőig és 55 literes gyűjtődobozzal." />
            </head>
            <body></body>
        </html>
        """

        claims = extract_web_claims("sku-2213", html)
        pairs = self._pairs(claims)

        self.assertIn(
            (
                "Meta leírás",
                "A Hyundai HYD-728 ágaprító csillagkerekes önbehúzó mechanizmussal, 44 mm átmérőig és 55 literes gyűjtődobozzal.",
            ),
            pairs,
        )


if __name__ == "__main__":
    unittest.main()
