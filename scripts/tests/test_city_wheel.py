# SPDX-License-Identifier: Apache-2.0
"""Geometry regressions for the wheel, including a non-integral cabin phase."""
from math import cos, radians, sin, tau
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_model import build, example
from city_roam import read_glb
from city_wheel import Wheel, wheel_meshes


class CityWheel(unittest.TestCase):
    def test_cabins_move_with_pivots_and_stay_upright(self):
        for phase in (0, -39.5):
            spec = Wheel(radius=18, cabin_diameter=2, cabins=16, phase_deg=phase)
            for detail in (False, True):
                parts = wheel_meshes(spec, detail=detail)
                self.assertEqual('Trim' in parts, detail)
                self.assertEqual(min(p[1] for p in parts['Steel'].positions), 0)
                h = spec.radius + spec.clearance + 1.15*spec.cabin_diameter
                shell = np.array(parts['Shell'].positions).reshape(spec.cabins, -1, 3)
                if phase == 0:
                    self.assertAlmostEqual(shell[:,:,1].min(), spec.clearance)
                local = []
                for i, vertices in enumerate(shell):
                    a = radians(phase) + i*tau/spec.cabins
                    pivot = [spec.radius*sin(a), h+spec.radius*cos(a), 0]
                    local.append(vertices-pivot)
                    np.testing.assert_allclose(local[-1], local[0], atol=1e-10)
                    self.assertAlmostEqual(local[-1][:,1].min(), -1.15*spec.cabin_diameter)
                for key in ('Rims', 'Spokes'):
                    self.assertGreater(min(abs(p[2]) for p in parts[key].positions), .5*spec.cabin_diameter)

    def test_rim_normals_and_ground_in_export(self):
        spec = Wheel()
        mesh = wheel_meshes(spec, detail=False)['Rims']
        xyz = np.asarray(mesh.positions)
        xyz[:,1] -= spec.radius + spec.clearance + 1.15*spec.cabin_diameter
        xy = xyz[:,:2]
        xy -= spec.radius*xy/np.linalg.norm(xy, axis=1)[:,None]
        xyz[:,2] -= np.sign(xyz[:,2])*(.63*spec.cabin_diameter+.015*spec.radius)
        self.assertTrue(np.all(np.sum(xyz*np.array(mesh.normals), axis=1)>0))
        with tempfile.TemporaryDirectory() as folder:
            recipe = example('ferris_wheel')
            recipe['dimensions'].update(radius=36, cabins=35, phase_deg=8)
            for mode in ('street','close'):
                path = Path(folder)/(mode+'.glb')
                info = build(recipe, path, detail=mode)
                self.assertEqual(info['height_m'], 76.548)
                self.assertTrue(read_glb(path)['meshes'])

    def test_reject_colliding_cabins_and_bad_dimensions(self):
        for row in (dict(cabins=96), dict(cabins=True), dict(cabin_diameter=-1),
                    dict(radius=0), dict(clearance=0), dict(phase_deg=float('nan'))):
            with self.subTest(row=row), self.assertRaises(ValueError):
                Wheel(**row)
