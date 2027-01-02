# SPDX-License-Identifier: Apache-2.0
import math
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_arch import Arch, COLORS, arch_meshes
from city_architecture import CircularArch
from city_geometry import glb_bytes


class StoneArch(unittest.TestCase):
    def test_detail_preserves_springings_crown_depth_and_closed_shell(self):
        for spec in (Arch(), Arch(8, 4, 0, 2, .6, 3), Arch(12, .5, 3, .4, .12, 53)):
            arc = CircularArch(spec.span, spec.rise, spec.spring)
            sizes = []
            for detail in (False, True):
                parts = arch_meshes(spec, detail=detail)
                self.assertEqual(set(parts), set(COLORS) if detail else {'Stone'})
                pts = [p for m in parts.values() for p in m.positions]
                self.assertAlmostEqual(max(p[1] for p in pts), spec.spring + spec.rise + spec.thickness)
                self.assertAlmostEqual(max(p[2] for p in pts), spec.depth / 2)
                self.assertAlmostEqual(min(p[2] for p in pts), -spec.depth / 2)
                for point in (arc.point(0), arc.point(.5), arc.point(1)):
                    self.assertLess(min(math.dist(p[:2], point[:2]) for p in pts), 1e-10)
                for x, y, z in pts:
                    offset = math.hypot(x, y - arc.centre_y) - arc.radius
                    self.assertLess(min(abs(offset), abs(offset - spec.thickness)), 1e-10)
                edges = Counter()
                vertices = iter(pts)
                for a, b, c in zip(vertices, vertices, vertices):
                    edges.update(((a, b), (b, c), (c, a)))
                self.assertTrue(all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()))
                data = glb_bytes("Arch", {k: (m, COLORS[k]) for k, m in parts.items()})
                sizes.append(len(data))
            self.assertLess(sizes[0], sizes[1])

    def test_single_centred_keystone_and_recessed_mortar(self):
        spec = Arch(blocks=11)
        parts = arch_meshes(spec)
        key = parts['Keystone'].positions
        self.assertAlmostEqual(min(x for x, _, _ in key), -max(x for x, _, _ in key))
        self.assertTrue(all(abs(z) == spec.depth / 2 for _, _, z in key))
        stone = max(z for _, _, z in parts['Stone'].positions)
        self.assertLess(stone, spec.depth / 2)
        self.assertLess(min(abs(z) for _, _, z in parts['Mortar'].positions), stone)

    def test_invalid_dimensions_or_stone_count(self):
        for settings in (dict(rise=0), dict(rise=3.01), dict(spring=-1), dict(depth=0),
                         dict(span=True), dict(depth=math.inf), dict(thickness=math.nan),
                         dict(thickness=-1), dict(blocks=2), dict(blocks=8), dict(blocks=151.0)):
            with self.assertRaises(ValueError):
                Arch(**settings)


if __name__ == "__main__":
    unittest.main()
