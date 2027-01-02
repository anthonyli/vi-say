# SPDX-License-Identifier: Apache-2.0
"""Exercise name-only projects with an empty project, no personal files, and no network."""

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_atlas import BASE, _index, atlas, resolve
from city_atlas_dem import TILES, elevation
from city_live import add_terrain, bind_districts
from city_production import map_config


def row(name, code, level, parent):
    return dict(name=name, adcode=code, level=level, parent=parent, lng=116.2, lat=37.8)


def collection(*rows):
    coords = [[116, 37], [117, 37], [117, 38], [116, 38], [116, 37]]
    features = []
    for item in rows:
        props = dict(item, parent={'adcode': item['parent']}, childrenNum=int(item['level'] != 'district'))
        features.append(dict(type='Feature', properties=props,
                             geometry=dict(type='MultiPolygon', coordinates=[[coords]])))
    return dict(type='FeatureCollection', features=features)


class Response(io.BytesIO):
    status = 200


def tile(height):
    out = io.BytesIO()
    whole, fraction = divmod(height, 1)
    r, g = divmod(int(whole)+32768, 256)
    Image.new('RGB', (256, 256), (r, g, round(fraction*256))).save(out, 'PNG')
    return out.getvalue()


class CityAtlas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)/'cache'
        self.project = Path(tmp.name)/'project'
        province = row('示范省', 130000, 'province', 100000)
        city = row('北岸市', 130100, 'city', 130000)
        other = row('西岸市', 130200, 'city', 130000)
        district = row('河口区', 130102, 'district', 130100)
        hill = row('山顶县', 130103, 'district', 130100)
        duplicate = row('河口区', 130201, 'district', 130200)
        metro = row('直辖市', 110000, 'province', 100000)
        self.data = {'all.json': [province, city, other, district, hill, duplicate, metro],
                     '100000_full.json': collection(province, metro),
                     '130000_full.json': collection(city, other),
                     '130100_full.json': collection(district, hill),
                     '110000_full.json': collection(row('城南区', 110101, 'district', 110000))}
        self.tile = tile(32.25)

    def request(self, req, **kwargs):
        if req.full_url.startswith(TILES):
            return Response(self.tile)
        self.assertTrue(req.full_url.startswith(BASE))
        return Response(json.dumps(self.data[req.full_url[len(BASE):]]).encode())

    def test_resolve_province_city_county_and_ambiguous_full_names(self):
        index = _index(json.dumps(self.data['all.json']).encode())
        for name in ('北岸', '北岸市', '示范省北岸', '示范 / 北岸市'):
            self.assertEqual(resolve(name, index)['adcode'], 130100)
        self.assertEqual(resolve('直辖', index)['adcode'], 110000)
        self.assertEqual(resolve('示范省北岸市河口区', index)['adcode'], 130102)
        with self.assertRaisesRegex(ValueError, '130102.*130201'):
            resolve('河口区', index)
        self.assertEqual(resolve('河口区', index, '130201')['adcode'], 130201)
        for name, code in [('河口区', '130100'), ('北', None), ('北岸', '../../x'), ('', None)]:
            with self.assertRaises(ValueError):
                resolve(name, index, code)

    def test_city_to_player_inputs_and_identical_offline_rebuild(self):
        with patch('city_atlas_dem.urlopen', side_effect=self.request):
            data = atlas('北岸', self.cache, name_en='Beian')
        with patch('city_atlas_dem.urlopen', side_effect=AssertionError('unexpected network')):
            self.assertEqual(data, atlas('北岸市', self.cache, offline=True, name_en='Beian'))
        self.project.mkdir()
        files = {**data['files'], '地图.json': data['map'], '足迹.json': []}
        for key, value in files.items():
            target = self.project/key
            target.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        cfg = map_config(self.project/'地图.json')
        self.assertEqual(cfg['series'], [dict(name='北岸', nameEn='Beian', id='130100', coords=[116.2, 37.8])])
        live = {}
        add_terrain(None, live, data['realtime'], self.project)
        shots = [dict(region=True, districtCode='130103')]
        bind_districts(dict(live=live, shots=shots))
        self.assertEqual(shots[0]['district'], 1)
        self.assertEqual(live['districts'][1]['name'], '山顶县')
        self.assertTrue(all(np.frombuffer(files['市域高程.bin'], '<u2') == 32))
        self.assertNotIn(str(self.cache), json.dumps(files['地图来源.json']))
        self.assertFalse((self.project.parent/'private').exists())

    def test_directly_governed_and_leaf_units(self):
        with patch('city_atlas_dem.urlopen', side_effect=self.request):
            self.assertEqual(atlas('直辖', self.cache)['map']['provinceId'], '110000')
            unit = atlas('山顶县', self.cache)
        self.assertEqual(unit['map']['current']['id'], '130103')
        self.assertEqual(len(unit['files']['区县轮廓.json']), 1)
        self.assertFalse((self.cache/'datav/130103_full.json').exists())

    def test_bad_geometry_and_corrupt_cache(self):
        with patch('city_atlas_dem.urlopen', side_effect=self.request):
            self.data['130100_full.json']['features'][1]['geometry']['coordinates'] = []
            with self.assertRaisesRegex(ValueError, '轮廓'):
                atlas('北岸', self.cache)
        self.assertFalse((self.cache/'datav/130100_full.json').exists())
        (self.cache/'datav/all.json').write_text('[]')
        with patch('city_atlas_dem.urlopen', side_effect=AssertionError('unexpected network')):
            with self.assertRaisesRegex(ValueError, '离线缓存'):
                atlas('北岸', self.cache, offline=True)

    def test_bilinear_grid_across_tile_seams_and_offline_hashes(self):
        def provider(request, **kwargs):
            i, j = request.full_url.removesuffix('.png').split('/')[-2:]
            return Response(tile(50.25 + 20*int(i) + 50*int(j)))
        args = ([-1, -1, 1, 1], 3, 3, self.cache)
        with patch('city_atlas_dem.urlopen', side_effect=provider):
            grid = elevation(*args, max_zoom=1)
        self.assertEqual(grid['dem'], [50.25, 60.25, 70.25, 75.25, 85.25, 95.25, 100.25, 110.25, 120.25])
        self.assertEqual(grid, elevation(*args, max_zoom=1, offline=True))
        (self.cache/'terrarium/1/1/1.png').write_bytes(tile(500))
        with self.assertRaisesRegex(ValueError, '离线缓存'):
            elevation(*args, max_zoom=1, offline=True)
        with self.assertRaisesRegex(ValueError, '高程范围'):
            elevation([2, 1, 1, 2], 3, 3, self.cache)


if __name__ == '__main__':
    unittest.main()
