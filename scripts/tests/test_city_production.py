# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts'))
from city_production import build_review, check_english_sentences, map_config, pacing, previous_street_map, supplement


class CityStory(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.script = self.base/'原稿.md'
        self.raw = '# 城\r\n\r\n老街。\r\n\r\n末句。\r\n'.encode()
        self.script.write_bytes(self.raw)
        self.out = self.base/'新稿.md'

    def config(self, name, value):
        p = self.base/name
        p.write_text(json.dumps(value, ensure_ascii=False))
        return p

    def test_full_english_checks_sentences_across_cues(self):
        rows = [dict(en='Which city'), dict(en='shall we visit next')]
        with self.assertRaisesRegex(ValueError, '英文字幕缺少句末标点'):
            check_english_sentences({}, rows)
        rows[1]['en'] += '?'
        check_english_sentences({}, rows)
        check_english_sentences(dict(scope='excerpt'), [dict(en='City streets')])

    def test_map_revision_uses_only_the_same_city_and_preserves_registration(self):
        last = self.base/'v1'
        (last/'media').mkdir(parents=True)
        (self.base/'latest').symlink_to(last)
        props = dict(map=dict(currentId='A'), routeStops=[dict(stableRoute=dict(file='route-basemap.jpg'))])
        def write():
            (last/'timeline.js').write_text('window.viSayPreview = '+json.dumps(dict(props=props))+';')
        write()
        self.assertIsNone(previous_street_map(self.base, 'B'))
        with self.assertRaisesRegex(ValueError, '配准参数'):
            previous_street_map(self.base, 'A')
        image = last/'media/route-basemap.jpg'
        image.touch()
        props['streetMap'] = dict(image=image.name, scale=.9, x=12, y=34, tile=512, zoom=10)
        write()
        self.assertEqual(previous_street_map(self.base, 'A'), dict(props['streetMap'], image=str(image.resolve())))

    def test_add_only_in_place_and_noop(self):
        rows = [dict(kind=kind, after='老街。', text=text, source='史料')
                for kind,text in [('school','学校。'),('product','产品。')]]
        cmd = [sys.executable, str(ROOT/'scripts/production.py'), 'city-supplement',
               str(self.script), str(self.config('增补.json', rows)), '--output', str(self.out)]
        subprocess.run(cmd, check=True, capture_output=True)
        self.assertEqual(self.out.read_bytes(), self.raw.replace('老街。'.encode(),
                         '老街。\r\n\r\n学校。\r\n\r\n产品。'.encode()))
        self.assertEqual(self.script.read_bytes(), self.raw)
        with self.assertRaises(FileExistsError):
            supplement(self.script, self.config('空.json', []), self.out)
        self.out.unlink()
        supplement(self.script, self.config('空.json', []), self.out)
        self.assertEqual(self.out.read_bytes(), self.raw)

    def test_ambiguous_anchor(self):
        self.script.write_text('老街。\n\n老街。')
        data = self.config('add.json',[dict(kind='school',after='老街。',text='某校。',source='校史')])
        with self.assertRaisesRegex(ValueError,'唯一'):
            supplement(self.script, data, self.out)
        self.assertFalse(self.out.exists())

    def test_map_snapshot_ends_at_current_city(self):
        records = [dict(id=str(i),name=str(i),coords=[110+i,30]) for i in range(3)]
        history = self.config('足迹.json',records)
        before = history.read_bytes()
        def area(code):
            return dict(type='Feature', properties=dict(adcode=code),
                        geometry=dict(type='Polygon', coordinates=[[[110,30],[111,30],[110,31],[110,30]]]))
        geom = self.config('geometry.json',dict(features=[area(123), area(0)]))
        settings=dict(current=records[1],footprints=history.name,provinceId=123,country=geom.name,districts=geom.name)
        result = map_config(self.config('map.json',settings))
        self.assertEqual([e['id'] for e in result['series']], ['0','1'])
        self.assertEqual(history.read_bytes(),before)
        self.assertNotIn('regions', result)
        settings['regions'] = geom.name
        self.assertEqual(map_config(self.config('map.json', settings))['regions'],
                         json.loads(geom.read_text()))

    def test_previous_cities_require_areas_from_the_series_or_current_plan(self):
        def city(code, name):
            return dict(id=code, name=name, coords=[116,29])
        def feature(code):
            return dict(properties=dict(adcode=code), geometry=dict(type='Polygon',
                coordinates=[[[115,28],[117,28],[116,30],[115,28]]]))
        past = [city('310000','上海'),city('360200','景德镇'),city('360100','南昌')]
        current = city('330100','杭州')
        ledger = self.config('series.json',past+[current,city('999999','未来一站')])
        country = self.config('country.json',dict(features=[feature(310000),feature(330000)]))
        settings = dict(current=current,footprints=ledger.name,provinceId=330000,country=country.name,
                        districts=self.config('local.json',dict(features=[feature(330101)])).name)
        plan = self.config('config.json',settings)
        with self.assertRaisesRegex(ValueError,'景德镇.*南昌'):
            map_config(plan)
        explicit = feature(360100)
        explicit['properties']['source'] = '本期原图'
        settings['regions'] = self.config('regions.json',dict(features=[explicit])).name
        plan = self.config('config.json',settings)
        self.config('series.geojson',dict(features=[
            dict(properties=dict(adcode=360200), geometry=dict(type='Point',coordinates=[117,29]))]))
        with self.assertRaisesRegex(ValueError,'景德镇'):
            map_config(plan)
        self.config('series.geojson',dict(features=[feature(i) for i in (360200,360100,330100,999999)]))
        self.assertEqual(map_config(plan)['regions']['features'],[explicit,feature(360200)])
        del settings['regions']
        result = map_config(self.config('config.json',settings))
        self.assertEqual([f['properties']['adcode'] for f in result['regions']['features']], [360200,360100])

    def test_actual_supplement_duration(self):
        shots = [dict(start=a, end=b, section=section, supplement=kind)
                 for a,b,section,kind in [(0,3,'老城',None), (3,4,'老城','school'),
                                          (4,7.25,'老城','school'), (7.25,10,'河岸',None)]]
        report = pacing(shots)
        self.assertEqual(report['supplement_seconds'], {'school':4.25,'product':0.0})
        self.assertEqual(report['runs'][1], dict(start=3,end=7.25,section='老城',supplement='school'))

    def test_city_review_requires_national_map_at_frame_zero(self):
        with wave.open(str(self.base/'a.wav'), 'wb') as wav:
            wav.setparams((1, 2, 8000, 0, 'NONE', ''))
            wav.writeframes(bytes(32000))
        caps = self.config('c.json', {'captions': [dict(id='later', start=.5, end=1,
                                                       text='本期城市', en='Our city')]})
        geometry = self.config('area.json', dict(features=[dict(properties=dict(adcode=123))]))
        city = dict(id='1', name='本期城市', coords=[110, 30])
        settings = self.config('map.json', dict(
            current=city, provinceId=123, country=geometry.name, districts=geometry.name,
            footprints=self.config('history.json', []).name))
        for first, map_file, error in [
                ({'start': 0, 'video': 'street.mp4'}, settings.name, '首镜'),
                ({'start': 0, 'image': 'cover.jpg'}, settings.name, '首镜'),
                ({'start': 0, 'map': 'local'}, settings.name, '首镜'),
                ({'start': 0, 'map': 'intro'}, None, '缺少本期地图配置'),
                ({'cue': 'later', 'map': 'intro'}, settings.name, '从 0 开始')]:
            with self.subTest(first=first, map_file=map_file):
                plan = dict(audio='a.wav', captions=caps.name, map=map_file,
                            shots=[first, {'start': 1, 'map': 'intro'}])
                with self.assertRaisesRegex(ValueError, error):
                    build_review(self.config('p.json', plan), self.out)
                self.assertFalse(self.out.exists())

    def test_invalid_alignment_does_not_publish(self):
        with wave.open(str(self.base/'a.wav'),'wb') as wav:
            wav.setparams((1,2,8000,0,'NONE',''));wav.writeframes(bytes(16000))
        cue=dict(id='a',text='街',en='Street',start=0,end=1)
        caps=self.config('c.json',dict(captions=[cue],audio_sha256='wrong'))
        plan=self.config('p.json',dict(audio='a.wav',captions=caps.name,shots=[dict(start=0,image='a.jpg')]))
        with self.assertRaisesRegex(ValueError,'音轨'):
            build_review(plan,self.out)
        self.config('c.json',dict(captions=[dict(cue,en='')]))
        with self.assertRaisesRegex(ValueError,'Bilingual'):
            build_review(plan,self.out)
        self.assertFalse(self.out.exists())

    def test_review_checks_mentions_and_measures_both_languages(self):
        with wave.open(str(self.base/'a.wav'), 'wb') as audio:
            audio.setparams((1, 2, 8000, 0, 'NONE', ''))
            audio.writeframes(bytes(48000))
        geometry = dict(type='FeatureCollection', features=[dict(type='Feature',
            properties=dict(adcode=1, name='测试'),
            geometry=dict(type='Polygon', coordinates=[[[110,30],[111,30],[111,31],[110,30]]]))])
        area = self.config('area.json', geometry)
        settings = self.config('map.json', dict(current=dict(id='1', name='测试', coords=[110,30]),
            provinceId=1, country=area.name, districts=area.name, footprints=self.config('h.json', []).name))
        plan = dict(scope='excerpt', title='测试', audio='a.wav', captions='c.json', map=settings.name,
                    shots=[dict(start=0, map='intro')], required_mentions=['渡口'], terms=['渡口'])
        cues = [dict(start=.3, end=1, text='走向渡', en='We head for the'),
                dict(start=1, end=2, text='口。', en='ferry crossing.')]
        self.config('c.json', dict(captions=cues))
        cmd = [sys.executable, str(ROOT/'scripts/production.py'), 'city-review',
               str(self.config('plan.json', dict(plan, required_mentions=['漏掉的地名']))),
               '--output-dir', str(self.out)]
        def run_review():
            return subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        run = run_review()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('缺少必讲名称：漏掉的地名', run.stderr)
        self.assertFalse(self.out.exists())
        self.config('plan.json', plan)
        self.config('c.json', dict(captions=[dict(cues[0], text='街'*40+'渡'),
                                              dict(cues[1], en='Wide words '*55)]))
        run = run_review()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('#1 0.3s zh-CN', run.stderr)
        self.assertIn('#2 1s en', run.stderr)
        self.assertFalse(self.out.exists())
        self.config('c.json', dict(captions=cues))
        run = run_review()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue((self.out/'index.html').is_file())
        self.assertIn('latest/index.html', (self.out/'index.html').read_text())
        self.assertFalse((self.out/'player.js').exists())
        self.assertTrue((self.out/'配套文件/技术文件/player.js').samefile(self.out/'v1/player.js'))
        preview = self.out/'v1'
        data = json.loads((preview/'timeline.js').read_text().split(' = ',1)[1].strip().rstrip(';'))
        opening = data['props']['shots'][0]['starlight']
        self.assertEqual(opening['districts'][0]['name'], '测试')
        self.assertTrue(opening['targets'])
        for layer in ('sky','lights'):
            self.assertTrue((preview/'media'/opening[layer]).is_file())
        link = self.out/'配套文件/播放与试听/地名逐句试听.html'
        self.assertIn('../../latest/', link.read_text())
        index = (self.out/'v1/地名逐句试听.html').read_text()
        self.assertIn('走向渡口。', index)
        self.assertIn('data-start="0.100" data-end="2.200"', index)
