# SPDX-License-Identifier: Apache-2.0
"""Setback tower geometry, glass bay alignment and independent GLB round trips."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_live_glb import optimize, read
from city_model import build, example
from city_tower import Tower, tower_meshes, tower_textures


def tier(width=22, depth=17, storeys=8, floor_height=3.5):
    return dict(width=width, depth=depth, storeys=storeys, floor_height=floor_height)


class CityTower(unittest.TestCase):
    def test_two_tier_glazing_and_frames_share_grid(self):
        spec = Tower([tier(28.4, 22.4, 10, 4), tier(20, 12, 3, 3.5)], bay=2.8)
        street = tower_meshes(spec, detail=False)
        close = tower_meshes(spec)
        self.assertNotIn('Transoms', street)
        self.assertIn('Transoms', close)
        self.assertEqual(street['Glass'].positions, close['Glass'].positions)
        walls = np.array(close['Glass'].positions).reshape(2, 4, 6, 3)
        np.testing.assert_allclose(walls[0, 0, [0, 2]], [[-14, 0, 11], [14, 40, 11]])
        np.testing.assert_allclose(walls[1, 0, [0, 2]], [[-9.8, 40, 5.8], [9.8, 50.5, 5.8]])
        normals = np.array(close['Glass'].normals).reshape(2, 4, 6, 3)
        self.assertTrue(np.all((walls*normals).sum(axis=-1) > 0))
        # Near mullions split the first front into ten bays aligned with the texture.
        boxes = np.array(close['Mullions'].positions).reshape(-1, 36, 3).mean(axis=1)
        centers = sorted(x for x, y, z in boxes if abs(z-11.08) < .001 and y < 40)
        np.testing.assert_allclose(centers, np.arange(-4, 5)*2.8, atol=1e-6)
        low, png = tower_textures(street, spec, False)['Glass']
        high, large = tower_textures(close, spec, True)['Glass']
        self.assertEqual(low, high)
        self.assertEqual(len(low), len(close['Glass'].positions))
        np.testing.assert_allclose(high[:3], [[0,1], [10/36,1], [10/36,3/13]])
        a, b = (np.asarray(Image.open(io.BytesIO(data))) for data in (png, large))
        np.testing.assert_array_equal(a, b[::2, ::2])

    def test_glb_after_live_pack_keeps_dimensions_and_materials(self):
        with tempfile.TemporaryDirectory() as name:
            for n, tiers in enumerate(([tier(6, 6, 1, 2.5)],
                                       [tier(45, 32, 30, 4), tier(38, 26, 5, 5)])):
                spec = json.loads(json.dumps(example('glass_tower')))
                spec['dimensions']['tiers'] = tiers
                w, d = tiers[0]['width'], tiers[0]['depth']
                h = sum(t['floor_height']*t['storeys'] for t in tiers)
                for mode in ('street', 'close'):
                    path = Path(name)/f'{n}-{mode}.glb'
                    result = build(spec, path, detail=mode)
                    self.assertEqual(result['height_m'], h)
                    raw = path.read_bytes()
                    for data in (raw, optimize(raw)[0]):
                        doc, buffers, reason = read(data)
                        self.assertFalse(reason)
                        self.assertEqual(len(doc['images']), 1)
                        self.assertEqual(buffers[doc['images'][0]['bufferView']][:4], b'\x89PNG')
                        materials = {m['name']: m['pbrMetallicRoughness'] for m in doc['materials']}
                        self.assertIn('baseColorTexture', materials['Glass'])
                        self.assertLess(materials['Glass']['roughnessFactor'], materials['Decks']['roughnessFactor'])
                        xyz = [doc['accessors'][m['primitives'][0]['attributes']['POSITION']] for m in doc['meshes']]
                        np.testing.assert_allclose(np.min([a['min'] for a in xyz], axis=0), [-w/2, 0, -d/2])
                        np.testing.assert_allclose(np.max([a['max'] for a in xyz], axis=0), [w/2, h, d/2])

    def test_tier_limits_and_bad_dimensions(self):
        Tower([tier(120, 120, 180, 5)], bay=1.5)
        Tower([tier()]*8, bay=6)
        for tiers in (None, [], [tier()]*9, [tier(), tier(24)], [tier(), tier(depth=18)],
                      [tier(width=True)], [tier(depth=float('inf'))], [tier(6, 5)],
                      [tier(storeys=True)], [tier(storeys=1.5)], [tier(storeys=0)],
                      [tier(storeys=175), tier()], [tier(storeys=140, floor_height=8)],
                      [tier(floor_height=float('nan'))], [dict(tier(), unknown=1)], [{}], [1]):
            with self.subTest(tiers=tiers), self.assertRaises(ValueError):
                Tower(tiers)
        for bay in (True, 0, 1.4, 6.1, '2', float('nan')):
            with self.subTest(bay=bay), self.assertRaises(ValueError):
                Tower(bay=bay)
