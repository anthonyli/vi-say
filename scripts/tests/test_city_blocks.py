# SPDX-License-Identifier: Apache-2.0
"""Geometry checks for the illustrative, explicitly labelled street layer."""
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_blocks import PAPER, WATER, PARK, clear_sites, enrich


def write(path, obj):
    path.write_text(json.dumps(obj), encoding='utf-8')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


class SiteClearanceTests(unittest.TestCase):
    def test_clearance_checks_courtyard_walls_and_map_scale(self):
        outer = [[0, 0], [12, 0], [12, 9], [0, 9]]
        courtyard = [[3, 2], [8, 2], [8, 7], [3, 7], [3, 2]]
        terrain = dict(metresPerUnit=10, buildings=[[9, outer, [courtyard]]],
                       trees=[[5, 4], [5.1, 5], [5, 5.5]])
        result = clear_sites(terrain, [dict(xz=[5, 4], clearance_m=15)])
        self.assertEqual(result, dict(buildings=0, trees=2))
        self.assertEqual(terrain['trees'], [[5, 5.5]], '相切的树干应保留')
        result = clear_sites(terrain, [dict(xz=[5, 4], clearance_m=21)])
        self.assertEqual(result, dict(buildings=1, trees=1))

    def test_overlap_and_metadata_only_on_working_copy(self):
        box = [[0, 0], [10, 0], [10, 10], [0, 10]]
        mapped = [8, box]
        extra = [5, [[x+11, z] for x, z in box], []]
        outline = [4, [[x+19, z+12] for x, z in box], []]
        source = dict(metresPerUnit=1, buildings=[mapped, extra, outline], trees=[],
                      illustrative=dict(buildings=2, trees=0))
        working = source.copy()
        sites = [dict(xz=[5, 5], clearance_m=0), dict(xz=[5, 5])]
        self.assertEqual(clear_sites(working, sites), dict(buildings=0, trees=0))
        sites += [dict(xz=[5, 5], clearance_m=.2), dict(xz=[10.5, 5], clearance_m=.6)]
        self.assertEqual(clear_sites(working, sites), dict(buildings=2, trees=0))
        self.assertEqual(working['buildings'], [outline])
        self.assertEqual(working['illustrative']['buildings'], 1)
        self.assertEqual(source['illustrative']['buildings'], 2)
        self.assertEqual(len(source['buildings']), 3)

    def test_invalid_site_cannot_clear_anything(self):
        terrain = dict(metresPerUnit=5, trees=[[5, 5]])
        for invalid in (-1, True, math.nan, math.inf):
            with self.assertRaises(ValueError):
                clear_sites(terrain, [dict(xz=[5, 5], clearance_m=20), dict(xz=[0, 0], clearance_m=invalid)])
            self.assertEqual(terrain['trees'], [[5, 5]])


class CityBlockTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.data = self.folder/'地形.json'
        self.texture = self.folder/'地色.png'
        self.road = self.folder/'路网.json'
        write(self.data, dict(surface='vector', streetscape=True, metresPerUnit=10, w=48, h=48,
                              trees=[[30, 15]], buildings=[[17, [[4, 24], [8, 24], [8, 21], [4, 21]], []]],
                              gw=2, gh=2, dem=[0, 0, 0, 0]))
        write(self.road, dict(roads=[dict(cls='primary', path=[[0, 26], [48, 26]])]))
        write(self.folder/'标注.json', dict(landmarks=[dict(name='书院', xz=[38, 29])]))
        write(self.folder/'路线模型.json', dict(street_models=[dict(xz=[18, 30], clearance_m=30)]))
        img = Image.new('RGB', (480, 480), PAPER)
        draw = ImageDraw.Draw(img)
        draw.rectangle((0, 270, 110, 479), WATER)
        draw.rectangle((200, 0, 300, 250), PARK)
        img.save(self.texture)

    def test_preserve_measured_geometry_and_keep_clearances(self):
        before = read(self.data)
        info = enrich(self.folder)
        self.assertIn('示意', info['attribution'])
        self.assertGreater(info['buildings'], 3)
        self.assertGreater(info['trees'], 2)
        result = read(self.data)
        self.assertEqual(result['buildings'][0], before['buildings'][0])
        self.assertEqual(result['trees'][0], before['trees'][0])
        self.assertEqual(len(result['buildings']), info['buildings'] + 1)
        self.assertEqual(len(result['trees']), info['trees'] + 1)
        self.assertTrue(result['streetscape'])
        self.assertEqual(result['illustrative'], info)

        def clear(x, z):
            self.assertFalse(4 <= x <= 8 and 21 <= z <= 24)
            self.assertFalse(20 <= x <= 30 and z <= 25)
            self.assertFalse(x <= 11 and z >= 27)
            self.assertGreater(abs(z-26), .85)
            self.assertGreater(math.dist([x, z], [18, 30]), 3)
            self.assertGreater(math.dist([x, z], [38, 29]), 1.8)
        for height, ring, holes in result['buildings'][1:]:
            self.assertTrue(3 < height < 21)
            self.assertEqual(len(ring), 4)
            self.assertEqual(ring[0][1], ring[1][1], '路边外墙应与道路平行')
            for x, z in ring:
                clear(x, z)
        for x, z in result['trees'][1:]:
            clear(x, z)

        with Image.open(self.texture) as im:
            image = im.convert('RGB')
            self.assertEqual(image.getpixel((80, 300)), WATER)
            self.assertEqual(image.getpixel((211, 201)), PARK)
            self.assertLess(image.getpixel((240, 260))[0], 165)
            self.assertGreater(len(image.getcolors()), 30)

    def test_stable_rerun_and_original_route(self):
        route = self.road.read_bytes()
        source, texture = self.data.read_bytes(), self.texture.read_bytes()
        info = enrich(self.folder)
        result = self.data.read_bytes(), self.texture.read_bytes()
        for _ in range(2):
            self.assertEqual(enrich(self.folder), info)
            self.assertEqual((self.data.read_bytes(), self.texture.read_bytes()), result)
            self.assertEqual(self.road.read_bytes(), route)
            self.data.write_bytes(source)
            self.texture.write_bytes(texture)

    def test_bridges_do_not_gain_frontage(self):
        write(self.road, dict(roads=[dict(cls='minor', path=[[0, 26], [48, 26]], brunnel='bridge')]))
        self.assertEqual(enrich(self.folder)['buildings'], 0)

    def test_steep_hills_do_not_gain_frontage(self):
        write(self.data, dict(read(self.data), dem=[0, 200, 0, 200]))
        self.assertEqual(enrich(self.folder)['buildings'], 0)

    def test_reject_custom_texture_and_preserve_files(self):
        Image.new('RGB', (480, 480), 'tomato').save(self.texture)
        before = self.data.read_bytes(), self.texture.read_bytes()
        with self.assertRaisesRegex(ValueError, '自定义'):
            enrich(self.folder)
        self.assertEqual((self.data.read_bytes(), self.texture.read_bytes()), before)
