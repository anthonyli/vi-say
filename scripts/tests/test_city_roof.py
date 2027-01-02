# SPDX-License-Identifier: Apache-2.0
import math
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_architecture import HipRoof
from city_geometry import glb_bytes
from city_roof import EAVE_THICKNESS, RIDGE_HEIGHT, roof_meshes


class RoofMeshes(unittest.TestCase):
    def assert_closed(self, *meshes):
        edges = Counter()
        for mesh in meshes:
            vertices = iter(mesh.positions)
            for a, b, c in zip(vertices, vertices, vertices):
                edges.update(((a, b), (b, c), (c, a)))
        self.assertTrue(edges)
        self.assertTrue(all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()))

    def test_shell_covers_plan_once_and_meets_at_shared_hips(self):
        for w, d in ((8, 8), (12, 6), (5, 9)):
            with self.subTest(width=w, depth=d):
                roof = HipRoof(w, d, 3.2, 2.1, .44, .76)
                parts = roof_meshes(roof, .4)
                self.assertEqual(set(parts), {"Roof", "Fascia", "Ridges", "Tiles"})
                surface = parts["Roof"]
                self.assertTrue(all(n[1] > 0 for n in surface.normals))
                vertices = iter(surface.positions)
                twice_area = sum((b[2] - a[2]) * (c[0] - a[0]) -
                                 (b[0] - a[0]) * (c[2] - a[2])
                                 for a, b, c in zip(vertices, vertices, vertices))
                self.assertAlmostEqual(twice_area, 2 * w * d)
                self.assert_closed(surface, parts["Fascia"])
                self.assert_closed(parts["Ridges"])
                self.assert_closed(parts["Tiles"])
                scene = glb_bytes("Hall", {k: (v, "#394859") for k, v in parts.items()})
                self.assertEqual(scene[:4], b"glTF")

    def test_tile_rolls_are_parallel_and_stop_below_the_crest(self):
        roof = HipRoof(6, 4, 3, 1.4, .22, .57)
        tiles = roof_meshes(roof, .4)["Tiles"]
        sampled = {(round(x, 8), round(z, 8)) for x, _, z in tiles.positions}
        # Follow the top of each rounded barrel on the +Z slope.
        for x in (.4, 1.2, 2):
            length = min(roof.run, 3 - x)
            expected = roof.tile_run(0, x, steps=math.ceil(12 * length / roof.run))
            for u, _, z in expected[:-1]:
                self.assertIn((round(u, 8), round(z, 8)), sampled)
        self.assertLess(max(y for _, y, _ in tiles.positions), roof.eave + roof.rise + RIDGE_HEIGHT)

    def test_coarse_silhouette_and_invalid_spacing(self):
        roof = HipRoof(6, 8, 3.5, 1.9, .23, .55)
        for detail in (False, True):
            parts = roof_meshes(roof, detail=detail)
            self.assertEqual("Tiles" in parts, detail)
            self.assert_closed(parts["Roof"], parts["Fascia"])
            levels = [y for mesh in parts.values() for _, y, _ in mesh.positions]
            self.assertAlmostEqual(min(levels), roof.eave - EAVE_THICKNESS)
            self.assertAlmostEqual(max(levels), roof.eave + roof.rise + RIDGE_HEIGHT)
        for spacing in (0, -1, math.nan, math.inf, True, .0001):
            with self.assertRaises(ValueError):
                roof_meshes(roof, spacing)


if __name__ == "__main__":
    unittest.main()
