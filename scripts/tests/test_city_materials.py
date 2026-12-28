# SPDX-License-Identifier: Apache-2.0
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_materials import masonry_maps, normals_from_height, timber_maps


def paving(**overrides):
    options = dict(module_m=(.5, .25), grid=(4, 8), color=(131, 124, 110),
                   mortar=(61, 59, 49), joint_m=.014, relief_m=.009, pixels=(256, 128))
    return masonry_maps(**{**options, **overrides})


class MasonryMaps(unittest.TestCase):
    def test_uv_and_buffers(self):
        m = paving()
        self.assertEqual(m.repeat_m, (2, 2))
        self.assertEqual(m.repeats(7, 3), (3.5, 1.5))
        for a in [m.color, m.normal, m.metallic_roughness]:
            self.assertEqual(a.shape, (128, 256, 3))
            self.assertEqual(a.dtype, np.uint8)
        packed = m.metallic_roughness
        self.assertTrue((packed[:, :, 0] == 255).all())
        self.assertGreater(np.std(packed[:, :, 1]), 5)
        self.assertTrue((packed[:, :, 2] == 0).all())
        normals = m.normal.astype(float)/127.5 - 1
        np.testing.assert_allclose(np.linalg.norm(normals, axis=2), 1, atol=.007)

    def test_physical_derivatives_wrap_and_use_positive_green(self):
        t = np.arange(32) * (2*np.pi/32)
        f = .03*(np.sin(t)[:, None] + np.sin(t)[None, :])
        normal = normals_from_height(f, (2, 1))
        a, b, _ = normal[0, 0].astype(int)
        self.assertLess(a, 127)
        self.assertGreater(b, 128)
        self.assertAlmostEqual((b-127.5)/(127.5-a), 2, delta=.15)
        np.testing.assert_array_equal(np.roll(normal, (2, -3), (0, 1)),
                                      normals_from_height(np.roll(f, (2,-3), (0,1)), (2, 1)))
        self.assertTrue((paving(relief_m=0).normal == [128, 128, 255]).all())

    def test_even_bond_and_reproducible_maps(self):
        a, b, c = paving(), paving(), paving(seed=17)
        for name in ('color', 'normal', 'metallic_roughness'):
            np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
            self.assertFalse(np.array_equal(getattr(a, name), getattr(c, name)))
        self.assertLess(a.color[8, 0].mean(), a.color[8, 32].mean())
        self.assertGreater(a.color[24, 0].mean(), a.color[24, 32].mean())
        self.assertLess(paving(stagger=False).color[24, 0].mean(), a.color[24, 0].mean())

    def test_invalid_dimensions(self):
        for bad in [dict(joint_m=.1), dict(relief_m=-.1), dict(grid=(3, 7)),
                    dict(module_m=(.5, 0)), dict(roughness=float('nan')),
                    dict(pixels=(4, 9)), dict(grid=(True, 8)), dict(color=(1, 2, 300))]:
            with self.subTest(**bad), self.assertRaises(ValueError):
                paving(**bad)
        with self.assertRaises(ValueError):
            normals_from_height(np.zeros((8, 8)), (0, 2))


class TimberMaps(unittest.TestCase):
    def tile(self, **options):
        params = dict(repeat_m=(1.2, .35), color=(150, 91, 51), pixels=(192, 96), rings=12)
        return timber_maps(**{**params, **options})

    def test_longitudinal_fibres_and_seams(self):
        t = self.tile(seed=17)
        self.assertEqual(t.repeats(2.4, .7), (2, 2))
        self.assertEqual(t.color.shape, (96, 192, 3))
        self.assertTrue((t.metallic_roughness[:, :, 2] == 0).all())
        values = t.color[..., 0].astype(float)
        self.assertGreater(np.abs(np.diff(values, axis=0)).mean(),
                           1.6 * np.abs(np.diff(values, axis=1)).mean())
        for axis in [0, 1]:
            a = np.moveaxis(values, axis, 0)
            self.assertLess(np.abs(a[0] - a[-1]).mean(), 2 * np.abs(np.diff(a, axis=0)).mean())
        for name in ('color', 'normal', 'metallic_roughness'):
            np.testing.assert_array_equal(getattr(t, name), getattr(self.tile(seed=17), name))
            self.assertFalse(np.array_equal(getattr(t, name), getattr(self.tile(seed=17, knots=0), name)))
        self.assertTrue((self.tile(relief_m=0).normal == [128, 128, 255]).all())

    def test_invalid_settings(self):
        for bad in [dict(repeat_m=(0, .4)), dict(pixels=(2049, 64)), dict(rings=20), dict(knots=-1),
                    dict(roughness=2), dict(relief_m=.1), dict(color=(31, np.nan, 48))]:
            with self.subTest(**bad), self.assertRaises(ValueError):
                self.tile(**bad)
        with self.assertRaises(ValueError):
            self.tile().repeats(1.0, -3.0)


if __name__ == '__main__':
    unittest.main()
