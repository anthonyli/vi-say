# SPDX-License-Identifier: Apache-2.0
"""Metre-scale portable models, without a reference edition or local assets."""
from collections import Counter
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from city_geometry import glb_bytes, Mesh
from city_kit_bowl import Bowl, bowl_meshes, bowl_textures
from city_kit_pagoda import Pagoda, pagoda_meshes
from city_live_glb import optimize, read
from city_model import build, example


class CityKit(unittest.TestCase):
    def test_shrinking_storeys_lifted_corners_and_recessed_portals(self):
        spec = Pagoda(height=24, diameter=10, sides=6, storeys=3, taper=.6)
        street = pagoda_meshes(spec, detail=False)
        close = pagoda_meshes(spec)
        self.assertIn('Balusters', close)
        self.assertEqual(street['Plinth'].positions, close['Plinth'].positions)
        for parts in (street, close):
            all_points = np.vstack([mesh.positions for mesh in parts.values()])
            self.assertAlmostEqual(all_points[:, 1].min(), 0)
            self.assertAlmostEqual(all_points[:, 1].max(), spec.height)
            self.assertAlmostEqual(np.hypot(all_points[:, 0], all_points[:, 2]).max(), 5)
            faces = np.array(parts['Eaves'].positions).reshape(-1, 3, 3)
            self.assertTrue(np.all(np.array(parts['Eaves'].normals)[:, 1] > 0))
            for storey, scale in zip(np.split(faces, spec.storeys), (1, .8, .6)):
                ring = storey.reshape(-1, 3)
                r = .9*5*scale
                angle = np.pi/spec.sides
                corners = np.unique(np.round(ring[np.isclose(np.hypot(ring[:, 0], ring[:, 2]), r)], 7), axis=0)
                self.assertEqual(len(corners), spec.sides)
                middle = ring[np.isclose(ring[:, 0], 0) & np.isclose(ring[:, 2], r*np.cos(angle))]
                self.assertLess(middle[:, 1].max(), corners[:, 1].min())
            z = .58*5*np.cos(angle)
            wall = np.asarray(parts['Masonry'].positions)
            front = wall[np.isclose(wall[:, 2], z)].reshape(-1, 3)
            self.assertGreater(len(front), 6)
            self.assertLess(max(p[2] for p in parts['Screens'].positions), z)
            # The wall below the spring line has a real opening at +Z.
            self.assertFalse(np.any((np.abs(front[:, 0]) < .08) & (front[:, 1] < 2)))

    def test_single_storey_and_unrailed_variants(self):
        for spec in (Pagoda(6, 6, 1, 4), Pagoda(46, 14, 7, 8, .68, False)):
            parts = pagoda_meshes(spec, detail=False)
            self.assertNotIn('Balusters', parts)
            self.assertAlmostEqual(max(p[1] for p in parts['Spire'].positions), spec.height)

    def test_continuous_bowl_rim_foot_and_wet_edge(self):
        for detail in (False, True):
            spec = Bowl()
            parts = bowl_meshes(spec, detail=detail)
            ceramic = parts['Porcelain']
            xyz = np.asarray(ceramic.positions)
            self.assertAlmostEqual(xyz[:, 1].max(), spec.height)
            self.assertAlmostEqual(xyz[:, 1].min(), 0)
            self.assertAlmostEqual(np.ptp(xyz[:, 0]), spec.diameter)
            self.assertGreater(np.linalg.norm(xyz[xyz[:, 1] == 0], axis=1).min(), .02)
            edges = Counter()
            for i in range(0, len(ceramic.positions), 3):
                a, b, c = ceramic.positions[i:i+3]
                edges.update([(a, b), (b, c), (c, a)])
            self.assertTrue(all(n == edges[b, a] == 1 for (a, b), n in edges.items()))
            np.testing.assert_allclose(np.linalg.norm(ceramic.normals, axis=1), 1)
            tea = parts['Tea']
            top = max(p[1] for p in tea.positions)
            wet = {p for p in tea.positions if p[1] == top}
            self.assertGreaterEqual(len(wet), 40)
            self.assertTrue(wet.issubset(set(ceramic.positions)))
            self.assertTrue(all(y > 0 for _, y, _ in tea.normals))
            self.assertLess(top, spec.height)
            uv, _ = bowl_textures(parts, spec, detail)['Porcelain']
            u = np.array(uv).reshape(-1, 3, 2)[:, :, 0]
            self.assertLess(np.ptp(u, axis=1).max(), .03)
        self.assertNotIn('Tea', bowl_meshes(Bowl(tea=False), detail=False))

    def test_examples_from_clean_directory_keep_materials_after_live_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cli = [sys.executable, '-B', str(SCRIPTS/'production.py'), 'city-model']
            for kind, material in (('porcelain_bowl', 'Porcelain'), ('stone_pagoda', 'Masonry')):
                recipe = base / f'{kind}.json'
                recipe.write_bytes(subprocess.check_output([*cli, '--example', kind], cwd=base))
                out = recipe.with_suffix('.glb')
                stats = json.loads(subprocess.check_output([*cli, recipe, '--output', out], cwd=base))
                self.assertEqual(stats['kind'], kind)
                self.assertLess(stats['bytes'], 1000000)
                raw = out.read_bytes()
                for data in (raw, optimize(raw)[0]):
                    doc, views, skip = read(data)
                    self.assertFalse(skip)
                    self.assertTrue(all('uri' not in x for x in doc['images'] + doc['buffers']))
                    materials = {m['name']: m['pbrMetallicRoughness'] for m in doc['materials']}
                    if kind == 'stone_pagoda':
                        self.assertGreater(materials['Spire']['metallicFactor'], .5)
                    else:
                        self.assertLess(materials['Tea']['roughnessFactor'], materials[material]['roughnessFactor'])
                    tex = materials[material]['baseColorTexture']['index']
                    image = doc['images'][doc['textures'][tex]['source']]
                    with Image.open(io.BytesIO(views[image['bufferView']])) as pic:
                        self.assertGreater(np.asarray(pic).std(), 8)

    def test_bad_parameters_create_no_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'bad.glb'
            for kind, patches in {
                'stone_pagoda': [dict(sides=5), dict(sides=True), dict(storeys=-2), dict(taper=1.2),
                                 dict(height=float('nan')), dict(balustrade=1)],
                'porcelain_bowl': [dict(diameter=0), dict(wall=.1), dict(height=0), dict(tea='yes')],
            }.items():
                for patch in patches:
                    recipe = example(kind)
                    recipe['dimensions'].update(patch)
                    with self.subTest(patch=patch), self.assertRaises(ValueError):
                        build(recipe, out)
                    self.assertFalse(out.exists())
        for bad in ({'Other': (.4, 0)}, {'Box': (.5, 2)}, {'Box': (False, .2)}, {'Box': (.5,)}):
            with self.assertRaises(ValueError):
                glb_bytes('Root', {'Box': (Mesh().box((0, 0, 0), (1, 2, 1)), '#887766')}, finishes=bad)
