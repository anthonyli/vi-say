# SPDX-License-Identifier: Apache-2.0
"""Rehearse the mistakes that caused costly revisions of complete city tours."""
import contextlib
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_city_roam import ROOT, episode, read, tetrahedron, write

from city_compare import series_pairs
from city_plan import create
from city_production import build_review, check_city_script, map_config
from city_series import STANDARD, architecture, current, rendered


class Series(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.file = episode(self.root)
        self.draft = self.root / '对齐字幕.json'
        self.route = self.root / '路线模型.json'
        self.plan = read(self.file)
        self.plan.update(series_standard=STANDARD, match_arcs=[[450,190,380],[360,155,307]])
        self.detail = next(s for s in self.plan['shots'] if s.get('cue') == 'detail')
        poses = [[0,.2,0,0,.4,8], [0,.1,0,.2,.3,7]]
        self.detail.update(poses=poses, cycles={}, height_check=dict(height_m=1.8), landmark='书院',
                           featured_view=dict(label='书院', poses=poses))
        spec = read(self.route)
        spec['street_models'].append(dict(model=self.detail['model'], label='书院', credit='测试', xz=[20,20], scale=.2))
        write(self.route, spec)
        data = read(self.draft)
        data['captions'][4:5] = [
            dict(id=f'shape{i}', text=text, en='Look.', start=6.4+1.5*i, end=7.84+1.5*i)
            for i, text in enumerate(['塔上。', '屋檐。', '看古桥。'])
        ]
        for i, model in enumerate(self.plan['match_cut']):
            model['cue'] = f'shape{i}'
        write(self.draft, data)
        write(self.file, self.plan)

    def test_new_full_plan_and_previous_formats(self):
        plan = read(create('新城', self.root / 'new', series=self.root/'empty'))
        self.assertTrue(current(plan))
        self.assertEqual(plan['pacing'], dict(target=4.78, pause=.46))
        self.assertEqual(plan['shots'][3]['cycles']['width'], 1920)
        self.assertEqual(plan['shots'][3]['featured_view']['label'], '')
        self.assertTrue(plan['blender'])
        self.assertFalse(current(dict(scope='full')))
        for scope in ['topic', 'excerpt']:
            self.assertFalse(current(dict(plan, scope=scope)))
        with self.assertRaisesRegex(ValueError, 'series_standard'):
            current(dict(plan, series_standard='typo'))

    def test_no_silent_fallback_to_old_style_or_flat_route(self):
        self.assertIn('学校', check_city_script(self.file, self.draft))
        for change, msg in [
            (dict(intro_style='starlight'), 'relief'),
            (dict(intro_video='old.mp4'), 'relief'),
            (dict(map_mode='2d'), '3d'),
            (dict(match_cut=[]), '三件'),
            (dict(match_arcs=[]), '交接弧'),
            (dict(shots=[*self.plan['shots'], dict(image='flat.jpg')]), '图片'),
            (dict(shots=[*self.plan['shots'], dict(video='stock.mp4')]), '独立视频'),
        ]:
            with self.subTest(msg=msg), self.assertRaisesRegex(ValueError, msg):
                write(self.file, dict(self.plan, **change))
                check_city_script(self.file, self.draft)
        write(self.file, dict(self.plan, intro_style='starlight', intro_override='指定旧版开场'))
        check_city_script(self.file, self.draft)
        write(self.route, dict(read(self.route), routeCamera='stable'))
        with self.assertRaisesRegex(ValueError, 'routeCamera'):
            build_review(self.file, None, check_only=True)

    def test_reference_uses_local_series_and_current_coverage(self):
        folder = self.root / 'series'
        folder.mkdir()
        chosen = {'实物1': 6, '地标近景': 21, '学校': 9, '无对应景别': 99}
        write(folder/'镜头参照.json', dict(edition='../v1', shots=chosen))
        plan = create('新城', self.root/'new', series=folder)
        self.assertEqual((plan.parent/read(plan)['series_reference']).resolve(), folder/'镜头参照.json')
        video = dict(kind='video', roam=True)
        shots = [{}, dict(video, role='match'), dict(video, station=0, start=2, end=3),
                 dict(video, station=0, start=3, end=4, model='hall.glb', height_check=True, cycles=True)]
        pairs = series_pairs(chosen, shots, {'学校': dict(start=2, end=4)})
        self.assertEqual([(p['reference'], p['current']) for p in pairs], [(6,1), (21,3), (9,3)])

    def test_external_city_and_overview_share_a_single_registered_file(self):
        plan = self.plan
        route = read(self.route)
        route.update(city_glb=plan['shots'][0]['model'], street_models=[])
        write(self.route, route)
        overview = plan['shots'][2]
        overview.pop('map')
        overview.update(model=route['city_glb'], poses=self.detail['poses'], label='俯瞰', credit='测试')
        write(self.file, plan)
        with patch('city_tour.build_tour', return_value='ready') as tour:
            self.assertEqual(build_review(self.file, None, tour_preview=self.root/'sample'), 'ready')
        media = tour.call_args.args[1]
        self.assertEqual([name for path, name in media if path == str(self.root / route['city_glb'])], ['street.glb'])

    def test_mandatory_order_and_feature_not_just_a_menu_label(self):
        for change, msg in [('remove', '主城全景'), ('districts', '主城全景'), ('swap', '主城全景'),
                            ('reorder', '五句'), ('no_feature', 'featured_view'),
                            ('duplicate', 'featured_view'), ('name_only', '沿途正文')]:
            plan = deepcopy(self.plan)
            shots = plan['shots']
            if change == 'remove':
                shots.pop(2)
            if change == 'districts':
                shots[2].pop('role')
            if change == 'swap':
                shots[2], shots[3] = shots[3], shots[2]
            if change == 'reorder':
                plan['match_cut'][2]['cue'] = 'travel'
            if change == 'no_feature':
                shots[4].pop('featured_view')
            if change == 'duplicate':
                shots[0]['featured_view'] = shots[4]['featured_view']
            if change == 'name_only':
                shots[4]['featured_view']['label'] = '另一座楼'
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, msg):
                write(self.file, plan)
                check_city_script(self.file, self.draft)

    def test_closeups_have_scale_and_are_in_city(self):
        spec = read(self.route)
        shots = self.plan['shots']
        with self.assertRaisesRegex(ValueError, 'street_models'):
            architecture({}, shots)
        with self.assertRaisesRegex(ValueError, 'landmark'):
            architecture(dict(street_models=[dict(model='shop.glb', label='糕点铺')]), shots)
        self.assertEqual(architecture(dict(city_glb='all.glb'), shots)['feature'], '书院')
        self.detail.pop('height_check')
        with self.assertRaisesRegex(ValueError, 'height_check'):
            architecture(spec, shots)
        self.detail['scale_note'] = '按门高和立面图估算，仅示意屋架'
        self.assertEqual(len(architecture(spec, shots)['closeups']), 1)
        self.detail['cycles'] = dict(width=320)
        with self.assertRaisesRegex(ValueError, '1920'):
            architecture(spec, shots)
        self.assertTrue(architecture(spec, shots, proof=True)['buildings'])
        self.detail.pop('cycles')
        with self.assertRaisesRegex(ValueError, 'cycles'):
            architecture(spec, shots)
        self.assertTrue(architecture(spec, shots, live=True)['buildings'])
        self.detail.pop('poses')
        with self.assertRaisesRegex(ValueError, '机位'):
            architecture(spec, shots, live=True)

    def bind_test_audio(self):
        # The original fixture is a continuous tone. Insert real quiet windows
        # into both copies and use a custom target for the deliberately dense text.
        data = read(self.draft)
        for key, rate in [('voice_only',16000), ('audio',8000)]:
            file = self.root / self.plan[key]
            raw = bytearray(file.read_bytes())
            for start in [1, 3, 8, 10, 13, 15, 17]:
                raw[44+start*rate*2:44+(start*2+1)*rate] = bytes(rate)
            file.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            if key == 'voice_only':
                data['audio_sha256'] = digest
            else:
                self.plan['mix_sha256'] = digest
        write(self.draft, data)
        self.plan['pacing'] = dict(target=9)
        write(self.file, self.plan)

    def test_bound_voice_and_full_preflight(self):
        with self.assertRaisesRegex(ValueError, '口播过快'):
            build_review(self.file, None, check_only=True)
        self.bind_test_audio()
        result = build_review(self.file, None, check_only=True)
        self.assertEqual(result['series']['feature'], '书院')
        self.assertEqual(result['audio']['pacing']['pause_median'], .5)
        self.assertEqual(result['roam']['cycles_shots'], 1)
        self.assertTrue(result['roam']['overview'])
        self.assertIn('历史事件', result['spoken_on_route'])

    def test_portable_city_preflight_without_private_projects(self):
        """Exercise the shipped CLI from a clean workspace with generated inputs only."""
        self.bind_test_audio()
        expected = build_review(self.file, None, check_only=True)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)

            def run(skill, *args):
                cmd = [sys.executable, '-E', '-B', skill/'scripts/production.py', *args]
                result = subprocess.run(cmd, cwd=base, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            package = base/'skill.zip'
            run(ROOT, 'pack', package)
            with zipfile.ZipFile(package) as archive:
                forbidden = {'private', 'work', 'outputs', 'archive', 'node_modules', '.cache', 'tests'}
                for name in archive.namelist():
                    self.assertTrue(forbidden.isdisjoint(Path(name).parts), name)
                archive.extractall(base)
            skill = base/'vi-say'
            starter = base/'starter'
            run(skill, 'city-plan', '测试城', '--memory', '--voice-only', '--output-dir', starter)
            plan = read(starter/'本期.json')
            self.assertNotIn('series_reference', plan)
            self.assertEqual(plan['memory']['source'], '')
            self.assertEqual(read(starter/'足迹.json'), [])
            self.assertEqual(read(starter/'路线模型.json')['routeCamera'], 'roam')

            coverage = json.loads(run(skill, 'city-check-script', self.file, self.draft))
            self.assertEqual(set(coverage), set(self.plan['coverage']))
            report = json.loads(run(skill, 'city-review', self.file, '--check-only'))
            for key in ('roam', 'audio', 'series', 'spoken_on_route'):
                self.assertEqual(report[key], expected[key], key)
            self.assertTrue(report['spoken_on_route'])
            self.assertTrue(all(item['shots'] for item in report['spoken_on_route'].values()))
            for name in ('scripts/city_live.py', 'scripts/city_live_glb.py', 'assets/city-story/live.html',
                         'assets/city-story/live-player.js', 'references/tools/city-live.md'):
                self.assertTrue((skill / name).is_file(), name)

            # With an existing local JS toolchain, build from the extracted package,
            # outside the source tree. A registered GLB must bypass the renderer.
            js = "import {runtimeLocation} from './assets/remotion/runtime.mjs';console.log(await runtimeLocation())"
            cache = Path(subprocess.check_output(['node','--input-type=module','-e',js], cwd=ROOT, text=True).strip())
            if (cache / '.ready.json').is_file():
                env = dict(os.environ, NARRATED_VIDEO_CACHE=str(cache.parent.parent), npm_config_offline='true')
                self.plan['realtime'] = dict(scene=tetrahedron(self.root / 'city.glb', 1.8), compact=True)
                self.detail.pop('cycles')
                write(self.file, self.plan)
                dest = base / 'preview'
                cmd = [sys.executable, '-E', '-B', skill/'scripts/production.py', 'city-review',
                       self.file, '--output-dir', dest]
                built = subprocess.run(cmd, cwd=base, env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(built.returncode, 0, built.stderr)
                page = dest/'v1/index.html'
                markup = page.read_bytes()
                self.assertIn(b'window.viSayPreview=', markup)
                self.assertIn(b'application/octet-stream', markup)
                for external in (b'<script src=', b'<video', b'.mp4', b'./media/', b'.glb.js', b'{{PROGRAM}}'):
                    self.assertNotIn(external, markup)
                self.assertFalse(list(dest.rglob('*.mp4')))
                self.assertFalse((page.parent/'media').exists())
                self.assertTrue(json.loads(run(skill,'check-delivery',page.parent/'delivery.json'))['complete'])

    def test_first_look_is_available_even_when_the_render_cannot_start(self):
        def simulate(args, **kwargs):
            self.assertTrue(args[1].endswith('build-tour.mjs'))
            self.assertTrue(read(Path(args[2]))['doc']['roam']['tourPreview'])
            folder = Path(args[3])
            folder.mkdir()
            (folder/'index.html').write_text('ready')
        old = self.root/'互动试逛'
        old.mkdir()
        (old/'index.html').write_text('previous')
        log = io.StringIO()
        with patch('city_pacing.audit_pace', return_value={}), patch('city_production.subprocess.run', simulate), \
             patch('city_production.cycles_environment', side_effect=ValueError('no Blender')), \
             contextlib.redirect_stderr(log), self.assertRaisesRegex(ValueError, 'no Blender'):
            build_review(self.file, self.root / 'review', bake_video=True)
        viewer = self.root/'互动试逛-2/index.html'
        self.assertIn(str(viewer), log.getvalue())
        self.assertEqual(viewer.read_text(), 'ready')
        self.assertEqual((old/'index.html').read_text(), 'previous')
        self.assertFalse((self.root/'review').exists())
        with patch('city_pacing.audit_pace', return_value={}), patch('city_production.subprocess.run') as run, \
             patch('city_production.cycles_environment', side_effect=ValueError('no Blender')), \
             contextlib.redirect_stderr(log), self.assertRaisesRegex(ValueError, 'no Blender'):
            build_review(self.file, self.root / 'review', bake_video=True)
        run.assert_not_called()
        self.assertEqual(log.getvalue().count(str(viewer)), 2)
        viewer.write_text('incomplete')
        with patch('city_pacing.audit_pace', return_value={}), patch('city_production.subprocess.run', simulate), \
             patch('city_production.cycles_environment', side_effect=ValueError('no Blender')), \
             contextlib.redirect_stderr(log), self.assertRaisesRegex(ValueError, 'no Blender'):
            build_review(self.file, self.root / 'review', bake_video=True)
        self.assertEqual((self.root/'互动试逛-3/index.html').read_text(), 'ready')

    def test_ledger_private_notes_do_not_reach_the_player(self):
        path = self.root/'地图.json'
        mapping = read(path)
        mapping['current'].update(preview='/private/index.html', evidence='私人介绍', episode='私人说明', nameEn='Town')
        write(path, mapping)
        public = map_config(path)['series'][0]
        self.assertEqual(set(public), {'id','coords','name','nameEn'})

    def test_compare_plan_to_actual_renderers_and_full_frame_counts(self):
        doc = dict(fps=24, shots=[{}, dict(roam=True, first=10, last=20, model='tower.glb', file='shot.mp4',
                                           cycles=dict(width=1920))])
        row = dict(index=1, frames=10, cycles='key', file='shot.mp4', model='tower.glb')
        file = self.root / '运镜.json'
        write(file, dict(fps=24, audit=[row]))
        self.assertEqual(rendered(self.root, doc)['cycles_frames'], 10)
        for audit in [[], [row,row], [dict(row, frames=9)], [dict(row, cycles=None)],
                      [dict(row, file='old.mp4')], [dict(row, model='old.glb')]]:
            write(file, dict(fps=24, audit=audit))
            with self.assertRaises(ValueError):
                rendered(self.root, doc)


if __name__ == '__main__':
    unittest.main()
