# SPDX-License-Identifier: Apache-2.0
"""Check the visible hull, the vehicle lane and the +X ship convention."""
from collections import Counter
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_ferry import COLORS, Ferry, ferry_meshes
from city_geometry import glb_bytes
from city_live_glb import optimize, read
from city_model import build, example
from city_traffic import build_traffic


class CityFerry(unittest.TestCase):
    def test_chines_are_closed_and_waterline_tapers(self):
        for spec in (Ferry(), Ferry(12, 4, .55, .28, .75, 2, -1, 0), Ferry(60, 18, 3, .04, 1.4, 30, 1, 16)):
            parts = ferry_meshes(spec)
            links = Counter()
            for key, count in [('Boot', 24), ('Hull', 32), ('House', 16), ('Deck', 8)]:
                mesh = parts[key]
                for i in range(0, count*3, 3):
                    a, b, c = mesh.positions[i:i+3]
                    nx, ny, nz = mesh.normals[i]
                    if key == 'Deck':
                        self.assertEqual(ny, 1)
                    elif key == 'Boot' and i < 24:
                        self.assertEqual(ny, -1)
                    else:
                        self.assertGreater(nx*a[0]+nz*a[2], 0)
                    links.update(((a,b), (b,c), (c,a)))
            self.assertTrue(all(count == links[b,a] == 1 for (a,b), count in links.items()))
            wl = [z for _, y, z in parts['Boot'].positions if y == 0]
            self.assertAlmostEqual(max(wl)-min(wl), spec.width*(1-spec.taper))
            self.assertEqual('Rubber' in parts, bool(spec.fenders))
            for detail in (False, True):
                parts = ferry_meshes(spec, detail=detail)
                all_points = np.array([p for mesh in parts.values() for p in mesh.positions])
                np.testing.assert_allclose(all_points[:, 0].min(), -spec.length/2)
                np.testing.assert_allclose(all_points[:, 0].max(), spec.length/2)
                self.assertAlmostEqual(all_points[:, 1].min(), 0)
                self.assertAlmostEqual(all_points[:, 1].max(), spec.deck_height+4.7)
                self.assertTrue(all(z*spec.cabin_side > .18*spec.width for _, _, z in parts['Windows'].positions))

    def test_moving_ship_has_one_flow_id_for_every_material(self):
        spec = Ferry(length=32, width=9, fenders=4)
        parts = ferry_meshes(spec, detail=False)
        scene = glb_bytes('Ferry', {k: (m, COLORS[k]) for k, m in parts.items()},
                          flow_ranges={k: [(1, 0, len(m.positions))] for k, m in parts.items()})
        tracks = build_traffic(dict(paths=[dict(points=[[0,0,0], [500,0,0]], lane=30, speed=4)],
                                    actors=[dict(id=1, path=0, origin=[0,0,0], yaw=0,
                                                 body='ship', length=spec.length)]))
        self.assertEqual(tracks['actors'][0]['length'], 32)
        for raw in (scene, optimize(scene)[0]):
            doc, blocks, reason = read(raw)
            self.assertFalse(reason)
            for mesh in doc['meshes']:
                attrs = mesh['primitives'][0]['attributes']
                slot = doc['accessors'][attrs['_FLOW']]
                values = np.frombuffer(blocks[slot['bufferView']], '<f4')
                self.assertTrue(np.all(values == tracks['actors'][0]['id']))
                self.assertEqual(len(values), doc['accessors'][attrs['POSITION']]['count'])

    def test_validation_rejects_unworkable_dimensions(self):
        with tempfile.TemporaryDirectory() as name:
            dst = Path(name)/'ferry.glb'
            spec = example('ferry')
            for opts in [dict(width=True), dict(length=11), dict(length=60, width=4), dict(taper=-1),
                         dict(deck_height=float('nan')), dict(rail_height=0), dict(cabin_length=15),
                         dict(fenders=17), dict(fenders=.1), dict(cabin_side=0), dict(cabin_side=True)]:
                with self.subTest(opts=opts), self.assertRaises(ValueError):
                    build(dict(spec, dimensions=opts), dst)
            self.assertFalse(dst.exists())
