# SPDX-License-Identifier: Apache-2.0
"""Exercise full-city readback without a browser, old editions, TTS or a network."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_city_quality_regions import edition
from test_city_roam import tetrahedron
from city_live import assemble
from city_live_assets import Store
from city_quality import inspect_html


def audio(duration=2, sample=b'\x00\x01'):
    data = io.BytesIO()
    with wave.open(data, 'wb') as wav:
        wav.setparams((1, 2, 8000, 0, 'NONE', ''))
        wav.writeframes(sample * (duration * 8000))
    return data.getvalue()


def props():
    doc = edition(2)
    doc['captions'][0]['start'] = .26
    for i, row in enumerate(doc['captions']):
        row['en'] = 'Stop ' + str(i + 1)
    doc['live']['districtStories']['100']['frame'] = 7
    doc['live'].update(chapters=[[0, '进城'], [1, '上岸']], terrain=dict(gw=2, gh=2),
                       vistas=[dict(label='河湾', pose=[0, 0, 0, 0, 0, 1])])
    shots = [dict(kind='map', first=0, last=2, relief=dict(zoom=1))]
    for i, name in enumerate(('a.glb', 'b.glb', 'c.glb'), 2):
        shots.append(dict(kind='model', model=name, first=i, last=i+1, role='match'))
    shots += [dict(kind='model', model='street.glb', first=5, last=7, role='overview'),
              dict(kind='route', station=0, first=7, last=10),
              dict(kind='model', model='a.glb', station=0, first=10, last=25,
                   featuredView=dict(label='塔门')),
              dict(kind='route', station=1, first=25, last=48)]
    stops = [dict(label='石塔', lat=31, lon=110, first=7, last=25, path=[[0, 0, 0]]),
             dict(label='码头', lat=31, lon=111, first=25, last=48, path=[[0, 0, 0], [1, 2, 0]])]
    return dict(doc, title='河湾一日', scope='full', introIndex=0, routeStops=stops, shots=shots)


class Quality(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.page, self.script = self.root/'城.html', self.root/'app.js'
        self.script.write_text('throw Error("Never execute untrusted pages");', encoding='utf-8')
        self.store = Store(self.root/'data')
        self.store.add('audio', audio())
        self.store.add('terrain-grid', bytes(8))
        self.store.add('terrain-texture', b'stub')
        for i, name in enumerate(('street.glb', 'a.glb', 'b.glb', 'c.glb'), 1):
            path = self.root/name
            tetrahedron(path, i)
            self.store.models({name: path})
        self.doc = props()

    def pack(self):
        assemble(self.store, self.doc, self.script, self.page)

    def test_frame_bound_route_and_not_implied_approval(self):
        self.pack()
        r = inspect_html(self.page)
        self.assertEqual(r['errors'], [])
        self.assertEqual(r['status'], 'needs_review')
        self.assertEqual(r['bookends']['opening']['frame'], 7)
        self.assertEqual(r['bookends']['closing']['frame'], 25)
        self.assertEqual(len(r['bookends']['objects']), 3)
        self.assertEqual(r['route'][0]['details'], [dict(frame=10, label='塔门')])
        self.assertEqual(r['route'][1]['origin'], '石塔')
        self.assertEqual(r['route'][0]['firstLine'], self.doc['captions'][0]['text'])
        self.assertEqual(inspect_html(self.page, r)['status'], 'blocked')
        self.assertFalse((self.root/'view.glb').exists())

    def test_strict_cli_requires_notes_on_these_bytes(self):
        self.pack()
        script = Path(__file__).resolve().parents[1]/'production.py'
        notes = self.root/'review.json'

        def cli(*args, ok):
            p = subprocess.run([sys.executable, '-B', str(script), 'city-quality', self.page, *args],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0 if ok else 1, p.stderr)
            return p

        cli('--report', notes, ok=True)
        cli('--report', notes, ok=False)
        r = json.loads(notes.read_text('utf-8'))
        review = r['review']
        for group in ['route', 'districts', 'observations']:
            for key, entry in review[group].items():
                entry.update(frame=entry['frame'] or 1, note=f'{group} 用例 {key}')
        notes.write_text(json.dumps(dict(quality=r)), encoding='utf-8')
        result = cli('--review', notes, '--handoff', ok=True)
        self.assertEqual(json.loads(result.stdout)['status'], 'reviewed')
        review['route']['1']['note'] = review['route']['2']['note']
        review['districts']['100']['frame'] += 1
        errors = ' '.join(inspect_html(self.page, r)['errors'])
        self.assertIn('需单独记录', errors)
        self.assertIn('核对本版实际帧号', errors)
        self.doc['title'] += ' 修订'
        self.pack()
        result = cli('--review', notes, '--handoff', ok=False)
        self.assertIn('版本不符', result.stdout)
        self.assertEqual(json.loads(result.stdout)['status'], 'blocked')

    def test_no_scout_or_broken_entrances(self):
        for change, reason in [
            (lambda d: d.update(scope='excerpt'), '节选'),
            (lambda d: d['live'].update(chapters=[]), '章节'),
            (lambda d: d['live'].update(vistas=[]), '全景'),
            (lambda d: d['captions'][1].update(en=' '), '字幕'),
            (lambda d: d['shots'][1].update(model='c.glb'), '三件'),
            (lambda d: d['shots'][2].update(first=1), '重叠'),
            (lambda d: d['shots'][6].pop('featuredView'), '近景'),
            (lambda d: d['routeStops'][1].update(path=[]), '来路'),
        ]:
            with self.subTest(reason=reason):
                self.doc = props()
                change(self.doc)
                self.pack()
                r = inspect_html(self.page)
                self.assertEqual(r['status'], 'blocked')
                self.assertIn(reason, ' '.join(r['errors']))

    def test_truncation_missing_timeline_missing_geometry_and_audio(self):
        self.pack()
        source = self.page.read_bytes()
        for data, reason in [(source[:-50], '尾部'), (source.replace(b'id="timeline"', b''), 'timeline'),
                             (b'<html>shortcut</html>', '单文件')]:
            self.page.write_bytes(data)
            self.assertIn(reason, ' '.join(inspect_html(self.page)['errors']))
        for data, reason in [(audio(sample=b'\0\0'), '静音'), (audio(1), '长度')]:
            self.store.add('audio', data)
            self.pack()
            self.assertIn(reason, ' '.join(inspect_html(self.page)['errors']))
        del self.store.index['street.glb']
        self.pack()
        self.assertIn('street.glb', ' '.join(inspect_html(self.page)['errors']))
