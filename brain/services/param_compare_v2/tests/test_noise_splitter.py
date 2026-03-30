from __future__ import annotations

import unittest

from services.param_compare_v2.splitters.combined_noise_splitter import parse_combined_noise


class NoiseSplitterTestCase(unittest.TestCase):
    def test_parse_combined_noise(self) -> None:
        self.assertEqual(
            parse_combined_noise("Zajszint - Lpa, Lwa, K (dB)", "96,7/104,5/3"),
            [
                ("noise_lpa_dba", "96,7"),
                ("noise_lwa_dba", "104,5"),
                ("noise_k_dba", "3"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
