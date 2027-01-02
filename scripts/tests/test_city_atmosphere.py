# SPDX-License-Identifier: Apache-2.0
"""The optional controls must leave previously planned sequences untouched."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_cycles import settings


class CityAtmosphere(unittest.TestCase):
    def test_defaults_preserve_old_manifest(self):
        self.assertEqual(settings({}), dict(samples=8, width=1920, light_scale=1,
                                            exposure=0, soft_radius=.25))

    def test_light_and_haze_are_independent(self):
        self.assertEqual(settings({'sky_strength': 0})['sky_strength'], 0)
        for cfg in [dict(haze_start=0, haze_end=40),
                    dict(sky_strength=1.2, haze_start=110, haze_end=1400)]:
            self.assertEqual(settings(cfg), {**settings({}), **cfg})

    def test_unusable_distances_and_strength_are_rejected(self):
        for cfg in [dict(haze_end=3), dict(haze_start=1), dict(haze_start=-1, haze_end=40),
                    dict(haze_start=1, haze_end=1), dict(haze_start=2, haze_end=1),
                    dict(haze_start=0, haze_end=math.inf), dict(sky_strength=True),
                    dict(sky_strength=-.1), dict(sky_strength=21)]:
            with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                settings(cfg)
