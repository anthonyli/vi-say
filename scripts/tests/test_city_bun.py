# SPDX-License-Identifier: Apache-2.0
"""The pleated bun must work on a table from either side, with no local files."""
from collections import Counter
from dataclasses import replace
import io
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_direction import make_models
from city_kit_bun import Bun, bun_meshes, bun_textures
from city_live_glb import read
from city_model import build


class CityBun(unittest.TestCase):
    def test_closed_shell_pleat_count_scale_and_normals(self):
        for spec in [Bun(.1, .035, 6), Bun(.06, .039, 17), Bun(.1, .11, 24)]:
            for detail in (False, True):
                parts = bun_meshes(spec, detail=detail)
                edges = Counter()
                for mesh in parts.values():
                    vertices = iter(mesh.positions)
                    for a, b, c in zip(vertices, vertices, vertices):
                        edges.update(((a, b), (b, c), (c, a)))
                    points = np.array(mesh.positions).reshape(-1, 3, 3)
                    normals = np.array(mesh.normals).reshape(-1, 3, 3)
                    a, b, c = points.transpose(1, 0, 2)
                    face = np.cross(b-a, c-a)
                    self.assertTrue(((normals*face[:, None]).sum(axis=2) > 0).all())
                    np.testing.assert_allclose(np.linalg.norm(normals, axis=2), 1)
                self.assertTrue(all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()))
                points = np.array(list(set(parts['Dough'].positions)))
                self.assertAlmostEqual(np.hypot(points[:, 0], points[:, 2]).max()*2, spec.diameter)
                self.assertEqual(points[:, 1].max(), spec.height)
                # Count separate contact patches on the top ridge.
                angle = np.arctan2(points[:, 0], points[:, 2])[points[:, 1] == spec.height]
                gaps = np.diff(np.sort(np.r_[angle, angle.min()+2*np.pi]))
                self.assertEqual((gaps > np.pi/spec.pleats).sum(), spec.pleats)

    def test_flip_rotates_one_surface_with_the_same_browning(self):
        spec = Bun(pleats=9)
        textures = []
        for bun in (spec, replace(spec, flipped=True)):
            parts = bun_meshes(bun)
            if bun.flipped:
                for name, mesh in parts.items():
                    p = np.array(original[name].positions)
                    np.testing.assert_allclose(mesh.positions, p*[1, -1, -1] + [0, spec.height, 0])
            else:
                original = parts
            self.assertEqual(min(p[1] for m in parts.values() for p in m.positions), 0)
            textures.append(bun_textures(parts, bun, True)['Crust'])
        self.assertEqual(textures[0], textures[1])
        uv, image = textures[0]
        self.assertTrue(np.all((np.array(uv) >= 0) & (np.array(uv) <= 1)))
        self.assertGreater(np.array(Image.open(io.BytesIO(image)))[:, :, 0].std(), 15)

    def test_tabletop_camera_and_embedded_materials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'models').mkdir()
            entries = {key: dict(label=key, source='实物尺寸', kind='pleated_bun',
                                 dimensions=dict(flipped=key == 'bottom', pan_fried=key != 'steam'))
                       for key in ('top', 'bottom', 'steam')}
            shots = make_models(entries, root, root, {}, {})
            self.assertEqual(shots['top']['poses'], shots['bottom']['poses'])
            for key, shot in shots.items():
                self.assertTrue(shot['tabletop'])
                self.assertGreater(shot['poses'][0][4], 1)
                self.assertLess(shot['poses'][1][4], .5)
                doc, _, error = read((root/shot['model']).read_bytes())
                self.assertFalse(error)
                self.assertEqual(len(doc.get('images', [])), int(key != 'steam'))
                if key != 'steam':
                    crust = next(m for m in doc['meshes'] if m['name'] == 'Crust')
                    pos = doc['accessors'][crust['primitives'][0]['attributes']['POSITION']]
                    self.assertAlmostEqual(pos['max'][1], .054*(1 if key == 'bottom' else .15))

    def test_invalid_recipes_leave_no_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'bad.glb'
            for dims in [dict(pleats=7.5), dict(pleats=25), dict(pleats=True), dict(height=0),
                         dict(flipped=1), dict(pan_fried='no'), dict(diameter=float('nan'))]:
                with self.assertRaises(ValueError):
                    build(dict(kind='pleated_bun', dimensions=dims), output)
                self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
