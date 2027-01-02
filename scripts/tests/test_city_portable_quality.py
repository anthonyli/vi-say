# SPDX-License-Identifier: Apache-2.0
"""Name-only start to full HTML and quality report from an extracted, offline skill."""

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_city_atlas import collection, row, tile
from test_city_roam import ROOT, read, write
from test_city_streets import ELEMENTS


def public_inputs(base):
    """Only the HTTP responses are fixtures. Use the actual map, DEM and street converters."""
    province = row('示范省', 130000, 'province', 100000)
    city = row('北岸市', 130100, 'city', 130000)
    river = row('河口区', 130102, 'district', 130100)
    hill = row('山顶县', 130103, 'district', 130100)
    districts = collection(river, hill)
    for feature, low, high in zip(districts['features'], [37, 37.8005], [37.8005, 38]):
        ring = [[116, low], [117, low], [117, high], [116, high], [116, low]]
        feature['geometry'] = dict(type='Polygon', coordinates=[ring])
    write(base/'all.json', [province, city, river, hill])
    write(base/'100000_full.json', collection(province))
    write(base/'130000_full.json', collection(city))
    write(base/'130100_full.json', districts)
    (base/'dem.png').write_bytes(tile(32.25))

    def move(p):
        if 'lon' in p:
            p.update(lon=p['lon']+6.2, lat=p['lat']+7.8)
        return p

    streets = json.loads(json.dumps(ELEMENTS), object_hook=move)
    write(base/'streets.json', dict(elements=streets))


# Mock the HTTP layer only during city-start, in a clean interpreter running the packaged CLI.
START = """
import io, runpy, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, 'vi-say/scripts')
from city_atlas import BASE
from city_atlas_dem import TILES

def reply(request, **kwargs):
    url = request.full_url
    if url.startswith(BASE):
        name = url[len(BASE):]
    elif url.startswith(TILES):
        name = 'dem.png'
    elif url.startswith('https://overpass-api.de/'):
        name = 'streets.json'
    else:
        raise AssertionError(url)
    data = io.BytesIO(Path(name).read_bytes())
    data.status = 200
    return data

with patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('network')), \
     patch('city_atlas_dem.urlopen', side_effect=reply):
    runpy.run_path('vi-say/scripts/production.py', run_name='__main__')
"""


def storyboard(project, segments):
    """Fill the shipped outline with fictional test narration and synthetic PCM pulses."""
    story = read(project/'分镜底稿.json')
    story.update(nameEn='Beian', terms=['渡口'])
    story['ending']['credits'] = ['模型　测试']
    examples = dict(object1=('porcelain_bowl', '瓷碗'), object2=('pleated_bun', '包子'),
                    object3=('stone_arch', '石桥'), landmark=('hip_hall', '书院'))
    for key, (kind, name) in examples.items():
        story['models'][key].update(kind=kind, label=name, source='测试图纸')
    story['models']['landmark'].update(coords=[116.1995, 37.7999], scale_note='测试尺寸')
    lines = {r['id']: r for r in story['lines']}
    lines['intro'].update(chapter='走进北岸', text='顺着河流来到北岸，看看桥头的生活。', en='Follow the river to Beian.')
    lines['invitation'].update(en='Which city should we visit next?')
    lines['shape_1'].update(text='桌上摆着一只瓷碗。', en='A porcelain bowl.')
    lines['shape_2'].update(text='包子刚刚出了蒸笼。', en='Hot steamed buns.')
    lines['shape_3'].update(text='窗外就是那座石桥。', en='A stone bridge.')
    lines['region'].update(text='石桥连着河口区和山顶县。', en='A bridge connects these districts.')
    lines['arrival'].update(chapter='河口区', text='河口区曾叫渡口。明代洪水淹桥。本地人阿林修桥。鱼饼外脆，配热茶。',
        en='Lin rebuilt the bridge after a flood. Try the fish cakes with tea.',
        area=dict(id='130102', title='河口区', body='从渡口的石桥走到书院。', source='测试地志',
                  url='https://example.org/river', through='detail'))
    lines['detail'].update(feature='书院', text='书院收藏着水墨画。江城大学教造船。市博物馆的瓷瓶有花纹。',
                           en='See the college and museum vase.')
    lines['travel'].update(chapter='山顶县', night=True, text='山顶县的船厂造木船。新码头开了夜市。诗人李白写《静夜思》，床前明月光。',
        en='Wooden boats and a night market at the pier. A poem by Li Bai.',
        area=dict(id='130103', title='山顶县', body='沿山路拜访造木船的师傅。', source='测试县志',
                  url='https://example.org/hill', through='travel'))
    lines['closing'].update(text='回到桥边，你还记得那位修桥的人吗？', en='Do you remember the builder?')
    cover = story['coverage']

    def topic(key, cue, detail, **fields):
        cover[key].update(cue=cue, detail=detail, source='测试地志', **fields)

    topic('代表风景', 'region', '石桥')
    topic('特色区县与周边', 'region', '河口区和山顶县')
    topic('历史事件', 'arrival', '淹桥', name='洪水', era='明代')
    topic('城名沿革', 'arrival', '曾叫渡口', steps=[dict(cue='arrival', text='渡口', mention='渡口')])
    topic('人物与文艺', 'arrival', '修桥', name='阿林', relation='本地人')
    topic('吃', 'arrival', '外脆', name='鱼饼')
    topic('喝', 'arrival', '热茶')
    topic('学校', 'detail', '教造船', name='江城大学')
    topic('展馆与展品', 'detail', '有花纹', name='市博物馆', exhibit='瓷瓶')
    topic('绘画与工艺', 'detail', '水墨画')
    topic('历史文化遗产', 'detail', '书院')
    topic('本地名片', 'detail', '收藏着水墨画', name='书院')
    topic('本地企业与产品', 'travel', '造木船', name='船厂')
    topic('游玩', 'travel', '夜市')
    topic('城市发展', 'travel', '新码头')
    topic('公共生活', 'travel', '开了夜市')
    topic('地方诗文', 'travel', '诗人', name='李白', work='静夜思', quote='床前明月光')
    write(project/'分镜.json', story)
    segments.mkdir()
    for i, line in enumerate(story['lines'], 1):
        with wave.open(str(segments/f'{i:03}.wav'), 'wb') as audio:
            audio.setparams((1, 2, 16000, 0, 'NONE', ''))
            pulse = b'\x00\x20' * 20 + b'\x00\xe0' * 20
            audio.writeframes(bytes(3200) + pulse * max(1200, 100*len(line['text'])) + bytes(3200))


class PortableCityQuality(unittest.TestCase):
    def test_full_city_from_clean_install(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            env = dict(os.environ, npm_config_offline='true')

            def run(*args, success=True):
                root = ROOT if args[0] == 'pack' else base/'vi-say'
                entry = ['-c', START] if args[0] == 'city-start' else [root/'scripts/production.py']
                cmd = [sys.executable, '-E', '-B', *entry, *args]
                p = subprocess.run(cmd, cwd=base, env=env, text=True, capture_output=True, timeout=90)
                self.assertEqual(p.returncode == 0, success, (args[0], p.stdout[-1000:], p.stderr[-2000:]))
                return p.stdout

            package = base/'skill.zip'
            run('pack', package)
            with zipfile.ZipFile(package) as archive:
                forbidden = {'private', 'archive', 'work', 'outputs', 'tests', '.cache', 'node_modules'}
                for name in archive.namelist():
                    self.assertTrue(forbidden.isdisjoint(Path(name).parts), name)
                archive.extractall(base)
            public_inputs(base)
            run('city-start', '北岸')
            project, segments, dest = base/'work/城市-北岸', base/'录音', base/'工程'
            self.assertNotIn('series_reference', read(project/'本期.json'))
            storyboard(project, segments)
            draft = base/'核稿'
            run('city-direct', project/'分镜.json', '--output-dir', draft, '--draft-only')
            walk = (draft/'沿途核稿.md').read_text(encoding='utf-8').splitlines()
            for topic, phrase in [('历史事件', '明代洪水淹桥'), ('人物与文艺', '阿林修桥'), ('吃', '鱼饼外脆'),
                                  ('公共生活', '新码头开了夜市')]:
                self.assertTrue(any(line.startswith(topic) and phrase in line for line in walk), topic)
            self.assertFalse((draft/'终混.wav').exists())
            run('city-direct', project/'分镜.json', '--output-dir', dest, '--segments', segments)
            cfg = dest/'本期.json'
            plan = read(cfg)
            route = read(dest/'路线模型.json')
            self.assertEqual(len(route['stops']), 2)
            for shot in plan['match_cut']:
                with (dest/shot['model']).open('rb') as model:
                    self.assertEqual(model.read(4), b'glTF')
            # With a local renderer exercise the actual geometry exporter. The
            # lightweight path uses the registered landmark made by this build.
            if not env.get('REMOTION_BROWSER_EXECUTABLE'):
                plan['realtime']['scene'] = route['street_models'][0]['model']
                write(cfg, plan)
            run('city-review', cfg, '--check-only')

            js = "import {runtimeLocation} from './assets/remotion/runtime.mjs';console.log(await runtimeLocation())"
            cache = Path(subprocess.check_output(['node', '--input-type=module', '-e', js], cwd=ROOT, text=True).strip())
            if not (cache/'.ready.json').is_file():
                self.skipTest('Offline HTML assembly needs the installed JS dependencies')
            env['NARRATED_VIDEO_CACHE'] = str(cache.parent.parent)
            run('city-review', cfg, '--output-dir', base/'preview')
            page = base/'preview/v1/index.html'
            self.assertTrue(json.loads(run('check-delivery', page.parent/'delivery.json'))['complete'])
            markup = page.read_text('utf-8')
            for token in ('<script src=', '<video', '.mp4', str(ROOT), str(base)):
                self.assertFalse(token in markup, token)
            head, marker, tail = markup.partition('window.viSayPreview=')
            preview, end = json.JSONDecoder().raw_decode(tail)
            props = preview['props']
            self.assertEqual(props['scope'], 'full')
            live = props['live']
            self.assertEqual([title for _, title in live['chapters']], ['走进北岸', '河口区', '山顶县'])
            self.assertEqual(live['chapters'][0][0], 0)
            self.assertEqual(set(live['districtStories']), {'130102', '130103'})
            self.assertIn('书院', [view['label'] for view in live['vistas']])
            self.assertTrue(all(row['en'] and row['text'] for row in props['captions']))
            for (start, title), code in zip(live['chapters'][1:], ['130102', '130103']):
                area = live['districtStories'][code]
                self.assertEqual(area['title'], title)
                self.assertEqual(area['frame'], math.ceil(start * props['fps'] - 1e-8))
                self.assertGreater(area['endFrame'], area['frame'])
            files = set(preview['store']['files'])
            self.assertTrue({'audio', 'reader', 'street.glb'} <= files)
            if env.get('REMOTION_BROWSER_EXECUTABLE'):
                site = dest/route['street_models'][0]['model']
                self.assertGreater(preview['store']['files']['street.glb']['size'], site.stat().st_size)
            objects = {s['model'] for s in props['shots'] if s.get('role') == 'match'}
            self.assertEqual(len(objects), 3)
            self.assertTrue(objects <= files)
            self.assertFalse(list(base.rglob('*.mp4')))
            # No sidecars, project or previous city's quality report in this folder.
            isolated = base/'detached/v1/index.html'
            isolated.parent.mkdir(parents=True)
            isolated.write_bytes(page.read_bytes())
            report = base/'quality.json'
            run('city-quality', isolated, '--report', report)
            audit = read(report)
            self.assertEqual(audit, read(base/'preview/配套文件/资料与核对/城市前审核对.json')['quality'])
            self.assertEqual(audit['status'], 'needs_review')
            self.assertEqual(audit['errors'], [])
            self.assertEqual(audit['metrics']['district_jumps'], 2)
            self.assertEqual(audit['metrics']['stops'], 2)
            self.assertEqual(set(audit['review']['districts']), {'130102', '130103'})
            # Recording starts are fractional (e.g. 575.28 frames). Both the route
            # and the district must use the first visible frame of the same line.
            for stop, area in zip(audit['route'], audit['districts']):
                self.assertEqual(stop['frame'], area['frame'])
                self.assertIn(area['name'], area['firstLine'])
                self.assertEqual(stop['firstLine'], area['firstLine'])
            run('city-quality', isolated, '--handoff', success=False)

            # Keep the district geometry but remove the corresponding narration link.
            del live['districtStories']['130103']
            damaged = json.dumps(preview, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
            isolated.write_text(head + marker + damaged + tail[end:], encoding='utf-8')
            blocked = base/'blocked.json'
            run('city-quality', isolated, '--report', blocked, success=False)
            audit = read(blocked)
            self.assertEqual(audit['status'], 'blocked')
            self.assertIn('山顶县', '\n'.join(audit['errors']))
