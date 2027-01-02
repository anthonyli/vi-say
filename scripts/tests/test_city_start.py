# SPDX-License-Identifier: Apache-2.0
"""Test the portable city workflow against a synthetic street, without live providers."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_production import map_config, read_json
from city_release import write_json
from city_start import register, snapshot, start


def area(code, name):
    ring = [[116, 37], [117, 37], [117, 38], [116, 38], [116, 37]]
    return dict(type='FeatureCollection', features=[dict(type='Feature',
                properties=dict(adcode=int(code), name=name),
                geometry=dict(type='Polygon', coordinates=[ring]))])


def atlas(city, cache, *, offline, adcode=None, name_en=None):
    code = adcode or '130100'
    current = dict(id=code, name=city, nameEn=name_en or '', coords=[116.2, 37.8])
    mapping = dict(current=current, provinceId='130000', footprints='足迹.json', country='全国.json',
                   districts='区县.json', regions='市界.geojson', places=[], attribution='测试边界')
    files = {'全国.json': area(130000, '示范省'), '市界.geojson': area(code, city),
             '区县.json': area(130102, '河口区'), '地图来源.json': {'source': '测试边界'},
             '地貌/网格.bin': b'\x01\x02'}
    return dict(map=mapping, files=files, realtime=dict(credit='示意图'), center=current['coords'])


def streets(origin, folder, *, cache, offline, radius_m):
    """Only the acquisition is mocked. Exercise city_geodata and route finding for real."""
    folder.mkdir()
    road = [[116.198, 37.8], [116.2, 37.8002], [116.202, 37.8]]
    house = [[116.199, 37.8], [116.199, 37.7998], [116.2, 37.7998], [116.199, 37.8]]
    data = dict(type='FeatureCollection', features=[
        dict(type='Feature', properties=dict(name='青石路', highway='secondary'),
             geometry=dict(type='LineString', coordinates=road)),
        dict(type='Feature', properties=dict(building='yes', height=12),
             geometry=dict(type='Polygon', coordinates=[house]))])
    bounds = [116.197, 37.799, 116.203, 37.801]
    write_json(folder/'路网.geojson', data)
    write_json(folder/'高程.json', dict(bounds=bounds, gw=2, gh=2, dem=[1, 2, 3, 4]))
    return dict(streets=folder/'路网.geojson', dem=folder/'高程.json', bounds=bounds,
                counts=dict(roads=1, buildings=1), attribution='测试路网及高程', places=[])


class CityStart(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        self.cache = self.root/'cache'
        self.target = self.root/'work'/'新片'
        self.series = self.root/'城市系列'
        for prop, target, action in [
            ('network', 'urllib.request.OpenerDirector.open', AssertionError('unexpected network')),
            ('atlas', 'city_atlas.atlas', atlas),
            ('streets', 'city_streets.prepare_streets', streets),
        ]:
            provider = patch(target, side_effect=action)
            setattr(self, prop, provider.start())
            self.addCleanup(provider.stop)

    def test_clean_project_and_geographic_route(self):
        cfg = start('北岸', self.target, cache=self.cache, offline=True)
        plan = read_json(cfg)
        self.assertEqual(cfg, self.target/'本期.json')
        self.assertEqual(plan['scope'], 'full')
        self.assertTrue(plan['realtime']['compact'])
        self.assertEqual(plan['realtime']['credit'], '示意图')
        self.assertNotIn('series_reference', plan)
        self.assertFalse((self.root/'private').exists())
        self.assertFalse(self.series.exists())
        self.assertEqual(read_json(self.target/'足迹.json'), [])
        self.assertEqual((self.target/'地貌/网格.bin').read_bytes(), b'\x01\x02')
        terrain = read_json(self.target/'地形.json')
        self.assertEqual(terrain['dem'], [1, 2, 3, 4])
        self.assertEqual(terrain['buildings'][0][0], 12)
        route = read_json(self.target/plan['route3d'])
        self.assertEqual([s['cue'] for s in route['stops']], ['arrival', 'travel'])
        for stop, lon in zip(route['stops'], [116.198, 116.202]):
            self.assertIn('青石路', stop['label'])
            self.assertAlmostEqual(stop['lon'], lon, places=6)
            self.assertAlmostEqual(stop['lat'], 37.8, places=6)
        scout = read_json(self.target/'街区试镜.json')
        self.assertEqual(scout['scope'], 'excerpt')
        self.assertEqual(scout['stops'], route['stops'])
        story = read_json(self.target/'分镜底稿.json')
        self.assertEqual(story['scope'], 'full')
        self.assertEqual(story['coverage'], plan['coverage'])
        self.assertEqual([r['scene'] for r in story['lines'] if r.get('match')],
                         ['object1','object2','object3'])
        self.assertEqual(story['models']['landmark']['coords'], [])
        self.assertEqual(story['stops'], route['stops'])
        brief = read_json(self.target/'取材单.json')
        self.assertEqual(brief['walk']['scout'], [s['label'] for s in route['stops']])
        self.assertIn('北岸', brief['walk']['prompts'][0])
        self.assertEqual(brief['districts'][0]['name'], '河口区')
        self.assertEqual(brief['center'], [116.2, 37.8])
        self.assertTrue(self.atlas.call_args.kwargs['offline'])
        self.assertTrue(self.streets.call_args.kwargs['offline'])
        self.assertFalse(self.network.called)

    def test_only_an_explicit_or_project_series_supplies_history_and_shot_reference(self):
        # Pretend a globally shared skill has somebody else's configuration.
        installed = self.root/'installed'
        foreign = installed/'private/city-series'
        foreign.mkdir(parents=True)
        write_json(foreign/'镜头参照.json', {'edition': 'foreign'})
        write_json(foreign/'足迹.json', [{'name': '不应读取'}])
        with patch('city_plan.__file__', str(installed/'scripts/city_plan.py')):
            cfg = start('北岸', self.target, cache=self.cache, offline=True)
        self.assertNotIn('series_reference', read_json(cfg))
        ledger = register(self.target, self.series)
        original = ledger.read_bytes()
        register(self.target, self.series)
        self.assertEqual(ledger.read_bytes(), original)
        self.assertEqual(len(read_json(ledger)), 1)
        reference = self.series/'镜头参照.json'
        write_json(reference, {'edition': 'mine'})
        next_dir = self.root/'work/第二期'
        second = start('南岸', next_dir, adcode='130200', name_en='Nanan', cache=self.cache,
                       center=[116.201, 37.8], radius=800, offline=True)
        self.assertEqual(self.streets.call_args.args[0], [116.201, 37.8])
        self.assertEqual(self.streets.call_args.kwargs['radius_m'], 800)
        self.assertEqual((next_dir/read_json(second)['series_reference']).resolve(), reference)
        second_map = map_config(next_dir/'地图.json')
        self.assertEqual([c['id'] for c in second_map['series']], ['130100', '130200'])
        self.assertEqual(second_map['series'][-1]['nameEn'], 'Nanan')
        self.assertEqual({f['properties']['adcode'] for f in second_map['regions']['features']},
                         {130100, 130200})
        self.assertEqual(ledger.read_bytes(), original)
        register(next_dir, self.series)
        self.assertEqual(len(read_json(ledger)), 2)
        self.assertEqual(len(read_json(next_dir/'足迹.json')), 1)
        self.assertFalse((self.series/'.register.lock').exists())

    def test_legacy_snapshot_keeps_geography_only_and_never_overwrites(self):
        self.series.mkdir()
        row = dict(id='130200', name='旧城', nameEn='Old', coords=[116, 37])
        old = self.series/'足迹.json'
        write_json(old, [dict(row, evidence='私人备注', preview='/path/to/local/file')])
        geometry = area(130200, '旧城')
        geometry['features'][0]['properties'].update(evidence='私人备注', preview='/path/to/local/file')
        write_json(old.with_suffix('.geojson'), geometry)
        before = old.read_bytes()
        snap = self.root/'copy'
        snap.mkdir()
        snapshot(self.series, snap)
        self.assertEqual(read_json(snap/'足迹.json'), [row])
        polygon, = read_json(snap/'足迹.geojson')['features']
        self.assertEqual(polygon['geometry'], geometry['features'][0]['geometry'])
        self.assertEqual(str(polygon['properties']['adcode']), '130200')
        self.assertNotIn('preview', polygon['properties'])
        self.assertNotIn('evidence', polygon['properties'])
        start('北岸', self.target, series=self.series, cache=self.cache, offline=True)
        with self.assertRaises(ValueError):
            register(self.target, self.series)
        self.assertEqual(before, old.read_bytes())
        self.assertFalse((self.series/'已讲城市.json').exists())

    def test_registration_keeps_only_geography(self):
        self.target.mkdir(parents=True)
        data = atlas('北岸', self.cache, offline=True)
        notes = {'evidence': '不传入新作品的记录', 'preview': '/path/to/local/preview.html'}
        data['map']['current'].update(notes)
        border = data['files']['市界.geojson']
        border['features'][0]['properties'].update(notes)
        write_json(self.target/'地图.json', data['map'])
        write_json(self.target/'市界.geojson', border)
        record, = read_json(register(self.target, self.series))
        self.assertEqual(record['city']['name'], '北岸')
        self.assertEqual(record['boundary']['geometry'], border['features'][0]['geometry'])
        for location in (record['city'], record['boundary']['properties']):
            self.assertFalse(notes.keys() & location.keys())

    def test_invalid_geography_cannot_break_existing_series(self):
        self.target.mkdir(parents=True)
        data = atlas('北岸', self.cache, offline=True)
        write_json(self.target/'地图.json', data['map'])
        write_json(self.target/'市界.geojson', data['files']['市界.geojson'])
        ledger = register(self.target, self.series)
        before = ledger.read_bytes()
        valid = dict(id='130200', name='南岸', coords=[116.3, 37.9])
        border = area(130200, '南岸')
        empty = area(130200, '南岸')
        empty['features'][0]['geometry']['coordinates'] = []
        cases = [(dict(valid, name=''), border), (dict(valid, coords=[201, 38]), border),
                 (valid, empty), (valid, area(130300, '别城'))]
        for city, geo in cases:
            with self.subTest(city=city, geo=geo):
                write_json(self.target/'地图.json', dict(current=city))
                write_json(self.target/'市界.geojson', geo)
                with self.assertRaises(ValueError):
                    register(self.target, self.series)
                self.assertEqual(ledger.read_bytes(), before)
                self.assertFalse((self.series/'.register.lock').exists())

    def test_download_failure_does_not_publish_partial_project_or_clear_cache(self):
        self.cache.mkdir()
        marker = self.cache/'verified'
        marker.write_bytes(b'keep')
        self.atlas.side_effect = ValueError('离线缓存缺失')
        with self.assertRaisesRegex(ValueError, '离线缓存缺失'):
            start('北岸', self.target, cache=self.cache, offline=True)
        self.streets.assert_not_called()
        self.atlas.side_effect = atlas
        self.streets.side_effect = ValueError('街区数据不完整')
        with self.assertRaisesRegex(ValueError, '街区数据不完整'):
            start('北岸', self.target, cache=self.cache, offline=True)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.target.parent.glob('.city-*')))
        self.assertEqual(marker.read_bytes(), b'keep')

    def test_reject_existing_target_dangling_link_and_nested_cache_before_download(self):
        self.target.mkdir(parents=True)
        sentinel = self.target/'手工稿'
        sentinel.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):
            start('北岸', self.target, cache=self.cache)
        self.assertEqual(sentinel.read_bytes(), b'keep')
        link = self.root/'missing-project'
        link.symlink_to(self.root/'missing', target_is_directory=True)
        with self.assertRaises(FileExistsError):
            start('北岸', link, cache=self.cache)
        self.assertTrue(link.is_symlink())
        with self.assertRaises(ValueError):
            start('北岸', self.root/'bad', cache=self.root/'bad/.cache')
        self.atlas.assert_not_called()
        self.streets.assert_not_called()
