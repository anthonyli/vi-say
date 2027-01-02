# SPDX-License-Identifier: Apache-2.0
"""Build a street from a small synthetic Overpass response and Terrarium height tile."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_geodata import build
from city_streets import _extract, _roads, prepare_streets


def point(x, y):
    return dict(lon=x, lat=y)


CENTER = [110, 30]
A, B, C, D = [point(x, y) for x, y in ((110, 30), (110, 30.001), (110.001, 30.001), (110.001, 30))]
ELEMENTS = [
    dict(type='way', id=1, geometry=[A, B, C, D, A], tags={'name': '古塔', 'building': 'yes', 'height': '19m'}),
    dict(type='way', id=2, geometry=[A, B], nodes=[10, 11], tags={'highway': 'primary', 'name': '南街'}),
    dict(type='way', id=3, geometry=[A, D], nodes=[10, 12], tags={'highway': 'secondary', 'name': '东街'}),
    dict(type='way', id=4, center=B, tags={'name': 'Museum', 'name:zh': '东馆', 'tourism': 'museum'}),
    dict(type='node', id=5, **C, tags={'highway': 'street_lamp'}),
    dict(type='node', id=6, **A, tags={'natural': 'tree'}),
]


def serve(request, *, timeout):
    if request.full_url.startswith('https://overpass-api.de/'):
        raw = BytesIO(json.dumps(dict(elements=ELEMENTS)).encode())
    else:
        raw = BytesIO()
        Image.new('RGB', (256, 256), (128, 13, 128)).save(raw, format='PNG')
        raw.seek(0)
    raw.status = 200
    return raw


class PublicStreetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out, self.cache = self.root/'scene', self.root/'cache'

    def test_real_converter_names_elevations_and_offline_reuse(self):
        with patch('city_atlas_dem.urlopen', side_effect=serve) as mock:
            result = prepare_streets(CENTER, self.out, cache=self.cache)
            self.assertGreaterEqual(mock.call_count, 2)
        with patch('city_atlas_dem.urlopen', side_effect=AssertionError('unexpected download')):
            rerun = prepare_streets(CENTER, self.out, cache=self.cache, offline=True)
            self.assertEqual(result, rerun)
        layers, credit, stops = build(result['streets'], None, result['dem'])
        self.assertFalse(stops, '候选地名不应自动变成讲解站点')
        self.assertEqual(set(p['name'] for p in result['places']), {'古塔', '东馆', '东街 × 南街'})
        self.assertEqual(next(p for p in result['places'] if p['name'] == '古塔')['coords'], [110.0005, 30.0005])
        terrain = layers['地形.json']
        self.assertEqual(len(terrain['streetLights']), 1)
        self.assertEqual(len(terrain['trees']), 1)
        self.assertEqual(terrain['buildings'][0][0], 19)
        self.assertEqual(set(terrain['dem']), {13.5})
        self.assertEqual(len(layers['路网.json']['roads']), 2)
        self.assertIn('OpenStreetMap', credit['attribution'])
        self.assertIn('Mapzen', credit['attribution'])
        report = json.loads(result['report'].read_text())
        self.assertEqual(report['crs'], 'WGS84')
        self.assertEqual(len(report['osm']['sha256']), 64)
        self.assertNotIn(str(self.root), result['report'].read_text())

    def test_clip_road_breaks_and_no_invented_crossings(self):
        pieces = list(_roads([[-1, 2], [1, 2], None, [3, 2], [7, 2]], [0, 0, 4, 4]))
        self.assertEqual(pieces, [[[0, 2], [1, 2]], [[3, 2], [4, 2]]])
        broken = dict(type='way', id=8, geometry=[A, None, B, A], tags={'building': 'yes'})
        below = dict(ELEMENTS[2], tags={'tunnel': 'yes', 'name': '隧道', 'highway': 'secondary'})
        _, counts, places = _extract([ELEMENTS[0], ELEMENTS[1], below, broken], [109, 29, 111, 31])
        self.assertEqual(counts['buildings'], 1)
        self.assertEqual(counts['omitted_polygons'], 1)
        self.assertNotIn('junction', [p['class'] for p in places])

    def test_courtyard_joins_reversed_edges_and_replaces_duplicate_shell(self):
        a, b, c = point(110.0002, 30.0002), point(110.0005, 30.0002), point(110.0004, 30.0004)
        relation = dict(type='relation', id=8, tags={'building': 'yes'}, members=[
            dict(type='way', role='outer', ref=1, geometry=[A, B, C]),
            dict(type='way', role='outer', ref=8, geometry=[A, D, C]),
            dict(type='way', role='inner', ref=9, geometry=[a, b, c, a]),
        ])
        features, counts, _ = _extract(ELEMENTS + [relation], [109, 29, 111, 31])
        self.assertEqual(counts['buildings'], 1)
        polygon, = [x for x in features if x['geometry']['type'] == 'Polygon']
        self.assertEqual(len(polygon['geometry']['coordinates']), 2)

    def test_no_clobber_no_unexpected_network_no_partial_data(self):
        with patch('city_atlas_dem.urlopen', side_effect=AssertionError('unexpected download')):
            for center, radius in (([30, 118], 400), (CENTER, 10), (CENTER, float('nan')), (None, 1600)):
                with self.assertRaises(ValueError):
                    prepare_streets(center, self.out, cache=self.cache, radius_m=radius)
            with self.assertRaisesRegex(ValueError, '离线缓存'):
                prepare_streets(CENTER, self.out, cache=self.cache, offline=True)
        for doc in (dict(elements=[], remark='timeout'), dict(elements=ELEMENTS[1:])):
            raw = BytesIO(json.dumps(doc).encode())
            raw.status = 200
            with patch('city_atlas_dem.urlopen', return_value=raw), self.assertRaisesRegex(ValueError, '--streets'):
                prepare_streets(CENTER, self.out, cache=self.cache)
            self.assertFalse(self.out.exists())
            self.assertFalse(list(self.cache.rglob('*.json')))
        self.out.mkdir()
        target = self.out/'街区来源.json'
        target.write_text('keep')
        with patch('city_atlas_dem.urlopen', side_effect=serve), self.assertRaises(FileExistsError):
            prepare_streets(CENTER, self.out, cache=self.cache)
        self.assertEqual(list(self.out.iterdir()), [target])
        self.assertEqual(target.read_text(), 'keep')

    def test_damaged_cache_stays_offline_until_explicit_online_repair(self):
        with patch('city_atlas_dem.urlopen', side_effect=serve):
            prepare_streets(CENTER, self.out, cache=self.cache)
        raw, = (self.cache/'overpass').glob('*.json')
        raw.write_text('{}')
        retry = self.root/'retry'
        with patch('city_atlas_dem.urlopen', side_effect=AssertionError('unexpected download')):
            with self.assertRaisesRegex(ValueError, '离线缓存'):
                prepare_streets(CENTER, retry, cache=self.cache, offline=True)
        with patch('city_atlas_dem.urlopen', side_effect=serve) as fetch:
            prepare_streets(CENTER, retry, cache=self.cache)
            self.assertEqual(fetch.call_count, 1)
        self.assertEqual((retry/'街区.geojson').read_bytes(), (self.out/'街区.geojson').read_bytes())
