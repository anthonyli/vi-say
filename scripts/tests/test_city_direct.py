# SPDX-License-Identifier: Apache-2.0
"""Offline city-start to city-direct integration, including the actual review preflight."""

import hashlib
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_city_start import atlas, streets
from city_direct import direct
from city_production import read_json
from city_release import write_json
from city_start import start


def recording(path, *, rate=16000, silent=False, width=2):
    # Three seconds including a pause in the middle, with 100 ms silence at either end.
    pad = bytes(width * (rate // 10))
    voice = bytes([0 if silent else 32]) * (width * rate)
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, width, rate, 0, 'NONE', ''))
        out.writeframes(pad + voice + bytes(width * rate) + voice + pad)


class CityDirect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.base, self.dest = self.root/'取材', self.root/'分镜'
        network = patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('network'))
        self.network = network.start()
        self.addCleanup(network.stop)
        with patch('city_atlas.atlas', side_effect=atlas), \
                patch('city_streets.prepare_streets', side_effect=streets):
            start('北岸', self.base, cache=self.root/'cache', series=self.root/'系列',
                  offline=True, infill=False)
        self.story = read_json(self.base/'街区试镜.json')
        self.lines = self.story['lines']
        self.lines[3].update(chapter='河口 & 青石路', source='https://example.org/?a=1&b=2',
            area=dict(id='130102', title='河口', body='本次试镜。', source='示范资料',
                      url='https://example.org/', through='travel'))
        self.path = self.base/'分镜稿.json'
        write_json(self.path, self.story)
        self.segments = self.root/'分句'
        self.segments.mkdir()
        for i in range(1, len(self.lines) + 1):
            recording(self.segments/f'{i:03}.wav')

    def tearDown(self):
        self.network.assert_not_called()
        self.assertFalse(list(self.root.glob('.city-*')))

    def test_draft_builds_landmark_in_copy_without_collecting_private_files(self):
        self.story['models'] = dict(tower=dict(kind='stone_pagoda', label='石塔', source='试验图',
            coords=[116.1995, 37.7999], scale_note='试验尺寸', clearance_m=12,
            dimensions=dict(height=18, diameter=8, sides=6, storeys=3)))
        self.lines.insert(4, dict(id='tower', scene='tower', text='这是一座石塔。', en='A stone tower.'))
        write_json(self.path, self.story)
        (self.base/'个人笔记.txt').write_text('不应转存', encoding='utf-8')
        (self.base/'终混.wav').write_bytes(b'old')
        original = (self.base/'地形.json').read_bytes()
        with patch('system_voice.write_speech') as speech:
            cfg = direct(self.path, self.dest, draft_only=True)
            speech.assert_not_called()
        self.assertEqual(cfg, self.dest/'本期.json')
        plan = read_json(cfg)
        self.assertEqual(plan['scope'], 'excerpt')
        self.assertEqual((self.base/'地形.json').read_bytes(), original)
        self.assertFalse(read_json(self.dest/'地形.json')['buildings'])
        route = read_json(self.dest/'路线模型.json')
        self.assertEqual(route['replaced'], dict(buildings=1, trees=0))
        walk = (self.dest/'沿途核稿.md').read_text('utf-8')
        self.assertIn('青石路 · 起点 → 青石路 · 沿线', walk)
        self.assertIn('上句　这是一座石塔。', walk)
        self.assertIn('看石塔（tower）', walk)
        site, = route['street_models']
        shot, = [s for s in plan['shots'] if s.get('cue') == 'tower']
        self.assertNotEqual(shot['model'], site['model'])
        for model in (shot, site):
            self.assertEqual((self.dest/model['model']).read_bytes()[:4], b'glTF')
        self.assertTrue((self.dest/plan['realtime']['shadow']).is_file())
        self.assertEqual(read_json(self.dest/'分句口播.json')['captions'],
                         [{k: r[k] for k in ('id', 'text', 'en')} for r in self.lines])
        for name in ('个人笔记.txt', '地貌', '终混.wav', '对齐字幕.json', '导览.html', '提示词'):
            self.assertFalse((self.dest/name).exists(), name)
        self.assertFalse(list(self.dest.rglob('*.mp4')))

    def test_measured_pcm_times_drive_chapters_guide_and_district(self):
        plan = read_json(direct(self.path, self.dest, segments=self.segments))
        live = plan['realtime']
        timing = read_json(self.dest/'对齐字幕.json')
        rows = timing['captions']
        self.assertEqual([r['id'] for r in rows], [r['id'] for r in self.lines])
        for i, row in enumerate(rows):
            # Retain 45 ms before and 95 ms after speech, and 380 ms between clips.
            self.assertAlmostEqual(row['start'], .1 + i * 3.52)
            self.assertAlmostEqual(row['end'] - row['start'], 3.14)
            self.assertEqual(live['chapters'][i], [row['start'] if i else 0, self.lines[i]['chapter']])
        audio = self.dest/'终混.wav'
        self.assertEqual(timing['audio_sha256'], hashlib.sha256(audio.read_bytes()).hexdigest())
        with wave.open(str(audio), 'rb') as mix:
            self.assertEqual(mix.getframerate(), 16000)
            self.assertEqual(mix.getnframes(), round((rows[-1]['end'] + .28) * 16000))
            mix.setpos(16000 * 3 // 2)
            self.assertEqual(mix.readframes(1600), bytes(3200))
        area = live['districtStories']['130102']
        self.assertEqual(area['frame'], math.ceil(rows[3]['start'] * plan['fps']))
        self.assertEqual(area['endFrame'], math.ceil(rows[4]['end'] * plan['fps']))
        self.assertEqual(area['title'], '河口')
        guide = (self.dest/live['guide']).read_text(encoding='utf-8')
        self.assertIn(f'href="#frame-{area["frame"]}">河口 &amp; 青石路</a>', guide)
        self.assertIn('https://example.org/?a=1&amp;b=2', guide)
        self.assertIn(self.lines[3]['source'], (self.dest/live['references']).read_text('utf-8'))
        self.assertFalse(list(self.dest.rglob('*.mp4')))

    def test_import_verifies_both_audio_identity_and_bilingual_script(self):
        direct(self.path, self.dest, segments=self.segments)
        audio, timing = self.dest/'终混.wav', self.dest/'对齐字幕.json'
        copy = self.root/'复用'
        direct(self.path, copy, audio=audio, timing=timing)
        for source in (audio, timing):
            self.assertEqual((copy/source.name).read_bytes(), source.read_bytes())
        bad = self.root/'错误'
        with self.assertRaisesRegex(ValueError, '哈希'):
            direct(self.path, bad, audio=self.segments/'001.wav', timing=timing)
        for field in ('id', 'text', 'en'):
            with self.subTest(field=field):
                changed = read_json(timing)
                changed['captions'][1][field] += 'x'
                write_json(copy/timing.name, changed)
                with self.assertRaisesRegex(ValueError, '逐一对应'):
                    direct(self.path, bad, audio=audio, timing=copy/timing.name)
                self.assertFalse(bad.exists())

    def test_system_narration_records_exact_input(self):
        with patch('system_voice.write_speech', side_effect=lambda text, path: recording(path)) as say:
            direct(self.path, self.dest, system_voice=True)
        self.assertEqual([c.args[0] for c in say.call_args_list], [r['text'] for r in self.lines])
        folder = self.dest/'提示词'
        calls = read_json(folder/'调用记录.json')['calls']
        self.assertEqual(len(calls), len(self.lines))
        for call, line in zip(calls, self.lines):
            self.assertEqual(call['tool'], 'system-default')
            self.assertEqual((folder/(call['sha256']+'.txt')).read_text('utf-8'), line['text'])

    def test_no_incomplete_full_film_before_narration(self):
        self.story.pop('scope')
        with patch('system_voice.write_speech') as say:
            for error in ('ending', '缺少题材'):
                write_json(self.path, self.story)
                with self.assertRaisesRegex(ValueError, error):
                    direct(self.path, self.dest, system_voice=True)
                self.assertFalse(self.dest.exists())
                self.story['ending'] = dict(credit='试镜')
            say.assert_not_called()

    def test_invalid_area_interval_fails_preflight_without_publishing(self):
        self.lines[3]['area']['through'] = 'area'
        write_json(self.path, self.story)
        with self.assertRaisesRegex(ValueError, '结束帧'):
            direct(self.path, self.dest, segments=self.segments)
        self.assertFalse(self.dest.exists())

    def test_reject_bad_wav_without_leaking_partial_mix(self):
        first = self.segments/'001.wav'
        first.write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'WAV 格式'):
            direct(self.path, self.dest, segments=self.segments)
        self.assertFalse(self.dest.exists())
        recording(first)
        for options, error in [(dict(rate=22050), '采样率不同'), (dict(silent=True), '配音为空'),
                               (dict(width=1), '16 位')]:
            with self.subTest(options=options):
                recording(self.segments/'002.wav', **options)
                with self.assertRaisesRegex(ValueError, error):
                    direct(self.path, self.dest, segments=self.segments)
                self.assertFalse(self.dest.exists())

    def test_exclusive_inputs_and_protected_target(self):
        for options in ({}, dict(audio=self.path), dict(timing=self.path),
                        dict(system_voice=True, segments=self.segments), dict(system_voice=True, draft_only=True)):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'draft-only'):
                direct(self.path, self.dest, **options)
        self.assertFalse(self.dest.exists())
        self.dest.mkdir()
        marker = self.dest/'手工稿'
        marker.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):
            direct(self.path, self.dest, draft_only=True)
        self.assertEqual(marker.read_bytes(), b'keep')
