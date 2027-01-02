# SPDX-License-Identifier: Apache-2.0
"""Check baked light fields in the same world coordinates as the live shaders."""

from copy import deepcopy
import math
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_lighting import lighting
from city_live import add_terrain


def block(w, n, e, s):
    return [[w, n], [e, n], [e, s], [w, s]]


def terrain():
    return dict(w=40, h=24, metresPerUnit=10, gw=2, gh=2, dem=[7, 7, 7, 7],
                verticalScale=.1, buildings=[], streetLights=[], trees=[])


class CityLighting(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_channels_match_world_scale_and_live_sun(self):
        t = terrain()
        t['buildings'] = [[20, block(6, 12, 9, 17), []],
                          [8, block(20, 3, 30, 12), [block(22, 5, 28, 10)]]]
        result = lighting(self.root, t, dict(roads=[]), [])
        self.assertEqual(set(result), {'shadow'})
        with Image.open(self.root/result['shadow']) as image:
            self.assertEqual(image.mode, 'RGB')
            def sample(x, z):
                return image.getpixel((int(x*image.width/t['w']), int(z*image.height/t['h'])))
            self.assertLess(sample(9.1, 14)[0], sample(12, 14)[0])
            self.assertGreater(sample(25, 7)[0], 249)  # Open courtyard.
            self.assertEqual(sample(5, 13)[1], 255)    # West of the building.
            self.assertEqual(sample(13, 13)[1], 255)   # Beyond the cast shadow.
            _, visibility, top = sample(10, 13)
            self.assertLess(visibility, 100)
            self.assertAlmostEqual(top*20/255-1, 2-.86/1.1, delta=.12)
            self.assertLess(sample(10, 11.75)[1], 100)  # Shadow travels north-east.
            self.assertGreater(sample(10, 17.3)[1], 245)

    def test_points_follow_ground_avoid_crossings_sites_water_and_occupied_lots(self):
        t = terrain()
        t.update(dem=[7, 11, 13, 17], streetLights=[[2, 2]],
                 buildings=[[10, block(16, 10, 19, 14), []]])
        network = dict(water=[block(4, 8, 12, 15)], roads=[
            dict(cls='primary', path=[[2, 12], [7.5, 12], [36, 12]]),
            dict(cls='service', path=[[24, 1], [24, 21]]),
            dict(cls='secondary', brunnel='bridge', path=[[1, 6], [36, 6]])])
        sites = [dict(xz=[29, 12], clearance_m=23)]
        fresh = deepcopy(t)
        result = lighting(self.root, t, network, sites)
        live = {}
        add_terrain(None, live, result, self.root)
        self.assertEqual(live, dict(shadow=True, glow=True, lights=True))
        lamps = np.fromfile(self.root/result['lights'], '<f4').reshape(-1, 5)
        self.assertGreater(len(lamps), 3)
        np.testing.assert_allclose(lamps[:, [0, 2]], t['streetLights'], atol=1e-5)
        with Image.open(self.root/result['glow']) as glow:
            self.assertLess(glow.getextrema()[1], 166)
            for i, (x, y, z, size, tint) in enumerate(lamps):
                self.assertAlmostEqual(y, .1*(4*x/40+6*z/24+5.01), places=5)
                self.assertTrue(0 < size < .4 and 0 <= tint <= 1)
                self.assertGreater(glow.getpixel((int(x*glow.width/40), int(z*glow.height/24))), 20)
                if i == 0:
                    self.assertEqual([x, z], [2, 2])
                    continue
                self.assertAlmostEqual(abs(z-12), .995, places=5)
                self.assertFalse(4 <= x <= 12 or 16 <= x <= 19)
                self.assertGreater(abs(x-24), .35)
                self.assertGreater(math.dist([x, z], [29, 12]), 2.3)
                self.assertTrue(all(math.dist([x, z], p) > 1.4 for p in t['streetLights'][:i]))
        # The same fixed emitters are used for every shot in a film.
        other = self.root/'repeat'
        lighting(other, fresh, network, sites)
        for path in result.values():
            self.assertEqual((self.root/path).read_bytes(), (other/path).read_bytes())

    def test_existing_asset_or_invalid_grid_never_changes_an_existing_layout(self):
        t = terrain()
        source = deepcopy(t)
        saved = self.root/'街区灯光.png'
        saved.write_bytes(b'prior')
        network = dict(roads=[dict(cls='secondary', path=[[1, 12], [35, 12]])])
        with self.assertRaises(FileExistsError):
            lighting(self.root, t, network, [])
        self.assertEqual(saved.read_bytes(), b'prior')
        self.assertEqual(t, source)
        with self.assertRaises(ValueError):
            lighting(self.root, dict(t, metresPerUnit=0), network, [])
        self.assertEqual(list(self.root.iterdir()), [saved])
