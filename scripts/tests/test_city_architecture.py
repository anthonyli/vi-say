# SPDX-License-Identifier: Apache-2.0
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_architecture import CircularArch, HipRoof


class ArchProfile(unittest.TestCase):
    def test_shallow_half_and_major_arcs_have_true_spring_and_crown(self):
        for rise in [1.6, 3, 4.1]:
            arch = CircularArch(span=6, rise=rise, spring=1.9)
            self.assertLess(math.dist(arch.point(0), (-3, 1.9, 0)), 1e-10)
            self.assertLess(math.dist(arch.point(1), (3, 1.9, 0)), 1e-10)
            self.assertLess(math.dist(arch.point(.5), (0, 1.9 + rise, 0)), 1e-10)
            for i in range(101):
                p = arch.point(i / 100, z=4)
                q = arch.point(i / 100, offset=.32, z=4)
                self.assertAlmostEqual(math.dist(p, (0, arch.centre_y, 4)), arch.radius)
                self.assertAlmostEqual(math.dist(p, q), .32)
            if rise > 3:
                self.assertGreater(arch.half_angle, math.pi / 2)
                self.assertLess(arch.point(.02)[0], -3)

    def test_invalid_span_depth_and_radius(self):
        for args in [(0, 2), (6, -1), (3, math.nan), (3, 2, True)]:
            with self.assertRaises(ValueError):
                CircularArch(*args)
        arch = CircularArch(6, 3)
        for args in [(1.2,), (.2, -3), (.3, 0, math.inf)]:
            with self.assertRaises(ValueError):
                arch.point(*args)


class RoofProfile(unittest.TestCase):
    def test_hip_seams_are_coincident_at_every_height(self):
        for w, d in [(12, 6), (5, 9), (8, 8)]:
            r = HipRoof(w, d, eave=3, rise=2, lift=.36, curvature=.51)
            for k in range(4):
                for i in range(101):
                    self.assertEqual(r.point(k, 1, i / 100), r.point((k + 1) % 4, -1, i / 100))
                self.assertAlmostEqual(r.point(k, 0, 0)[1], 3)
                self.assertAlmostEqual(r.point(k, 1, 0)[1], 3.36)
                self.assertAlmostEqual(r.point(k, .8, 1)[1], 5)
            self.assertEqual(math.dist(r.point(0, -1, 1), r.point(0, 1, 1)), max(0, w - d))
            self.assertEqual(math.dist(r.point(1, -1, 1), r.point(1, 1, 1)), max(0, d - w))

    def test_parallel_tiles_end_exactly_at_a_hip_or_the_ridge(self):
        r = HipRoof(12, 7.2, 2, 1.8, .34, .61)
        for side in range(4):
            for along in [-3.298, -1.45, 0, 1.19, 3.46]:
                samples = r.tile_run(side, along, steps=9)
                self.assertEqual(len(samples), 10)
                for p in samples:
                    axis = 2 if side % 2 else 0
                    self.assertAlmostEqual(p[axis], (-1 if side in (1, 2) else 1) * along)
                inset = min(r.run, r.half_span(side) - abs(along))
                if inset == r.run:
                    self.assertAlmostEqual(samples[-1][1], 3.8)
                else:
                    end = r.point(side, math.copysign(1, along), inset / r.run)
                    self.assertLess(math.dist(end, samples[-1]), 1e-10)

    def test_bad_dimensions_and_coordinates(self):
        for args in [(6, 0, 2, 3), (6, 5, 2, 1, 1), (6, 5, 2, 1, .1, 1.1), (6, 5, math.inf, 1)]:
            with self.assertRaises(ValueError):
                HipRoof(*args)
        roof = HipRoof(9, 6, 2, 1)
        for args in [(4, 0, 0), (1, math.nan, .1), (0, -.5, 1.2), (1, 1.2, .1)]:
            with self.assertRaises(ValueError):
                roof.point(*args)
        for args in [(1, 3), (0, 0, 0), (2, 0, 5000)]:
            with self.assertRaises(ValueError):
                roof.tile_run(*args)
