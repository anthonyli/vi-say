# SPDX-License-Identifier: Apache-2.0
"""Geometry and GLB regression checks for two-post gateways."""
from collections import Counter
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from city_gate import Gate, gate_meshes
from city_live_glb import optimize, read
from city_model import build, example


class CityGate(unittest.TestCase):
    def test_posts_seated_and_opening_clear_in_both_levels(self):
        for spec in (Gate(), Gate(2, 3.2, .4), Gate(8, 15, .5)):
            p, h, span = spec.post, spec.height, spec.span
            for detail in (False, True):
                parts = gate_meshes(spec, detail=detail)
                self.assertEqual('Relief' in parts, detail)
                self.assertAlmostEqual(min(y for _, y, _ in parts['Bases'].positions), 0)
                trim = np.array(parts['Mouldings'].positions)
                self.assertAlmostEqual(max(trim[:, 1]), h)
                posts = np.array(parts['Posts'].positions)
                self.assertAlmostEqual(min(abs(posts[:, 0])), span / 2)
                self.assertAlmostEqual(min(posts[:, 1]), max(y for _, y, _ in parts['Bases'].positions))
                self.assertTrue(np.any(np.isclose(trim[:, 1], max(posts[:, 1]))))
                # No triangle spans the centreline below the bottom beam.
                faces = np.vstack([m.positions for m in parts.values()]).reshape(-1, 3, 3)
                below = faces[faces[:, :, 1].min(axis=1) < h - 4*p - 1e-6]
                self.assertTrue(np.all((below[:, :, 0].max(axis=1) < 0)
                                       | (below[:, :, 0].min(axis=1) > 0)))
                self.assertAlmostEqual(min(y for _, y, _ in parts['Lintels'].positions), h-4*p)

    def test_curved_brackets_and_scrolls_closed_and_outward(self):
        parts = gate_meshes(Gate())
        for name in ('Brackets', 'Relief'):
            mesh = parts[name]
            edges = Counter()
            for i in range(0, len(mesh.positions), 3):
                a, b, c = mesh.positions[i:i+3]
                edges.update(((a, b), (b, c), (c, a)))
            self.assertTrue(all(n == edges[b, a] == 1 for (a, b), n in edges.items()))
            a, b, c = np.array(mesh.positions).reshape(-1, 3, 3).transpose(1, 0, 2)
            self.assertGreater(np.sum(a*np.cross(b, c)), 0)

    def test_plaque_on_single_front_face_survives_live_pack(self):
        recipe = example('stone_gate')
        recipe['artwork'] = 'inscription.png'
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / recipe['artwork']
            Image.new('RGB', (48, 12), '#775533').save(source)
            for level in ('street', 'close'):
                out = folder / (level + '.glb')
                build(recipe, out, detail=level, base=folder)
                doc, buffers, reason = read(optimize(out.read_bytes())[0])
                self.assertFalse(reason)
                self.assertEqual(len(doc['images']), 1)
                self.assertEqual(buffers[doc['images'][0]['bufferView']], source.read_bytes())
                parts = gate_meshes(Gate(), detail=level == 'close')
                self.assertEqual(parts['Print'].normals, [(0, 0, 1)] * 6)
                face = np.array(parts['Print'].positions)
                centre = (max(face[:, 1]) + min(face[:, 1]))/2
                beams = np.array(parts['Lintels'].positions).reshape(-1, 3, 3)
                behind = beams[(beams[:, :, 1].min(axis=1) < centre)
                               & (beams[:, :, 1].max(axis=1) > centre)]
                self.assertGreater(min(face[:, 2]), behind[:, :, 2].max())

    def test_invalid_gate_dimensions(self):
        for dims in (dict(span=True), dict(post=0), dict(post=float('nan')),
                     dict(height='6'), dict(span=.4), dict(height=2), dict(span=50)):
            with self.subTest(dims=dims), self.assertRaises(ValueError):
                Gate(**dims)
