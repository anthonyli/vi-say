# SPDX-License-Identifier: Apache-2.0
"""Exercise the actual city commands with generated geometry and synthetic test audio."""

import hashlib
import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from check_delivery import check
from city_editorial import TOPICS
from city_plan import create
from city_production import build_review, check_city_script
from city_roam import (
    bind_story,
    check_voice,
    narrated_footage,
    prepare,
    read_glb,
    rights_review,
    screen,
)
from preview_versions import share_city_version
from revise_delivery import create as revise

ROOT = Path(__file__).resolve().parents[2]


def write(file, data):
    file.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return file.name


def read(file):
    return json.loads(file.read_text(encoding='utf-8'))


def tone(file, secs=2, freq=221, rate=8000, lead=0):
    with wave.open(str(file), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', ''))
        stream.writeframes(
            b''.join(
                struct.pack(
                    '<h', round(4000 * math.sin(2 * math.pi * freq * i / rate)) if i >= lead * rate else 0
                )
                for i in range(rate * secs)
            )
        )


def tetrahedron(file, height):
    p = [[0, height, 0], [-1, -1, -1], [1, -1, -1], [0, -1, 1]]
    triangles = [0, 2, 1, 0, 1, 3, 0, 3, 2, 1, 2, 3]
    data = b''.join(struct.pack('<fff', *p[i]) for i in triangles)
    doc = dict(
        asset={'version': '2.0'},
        scene=0,
        scenes=[dict(nodes=[0])],
        nodes=[dict(mesh=0)],
        meshes=[dict(primitives=[dict(attributes=dict(POSITION=0), material=0)])],
        materials=[dict(doubleSided=True, pbrMetallicRoughness=dict(baseColorFactor=[0.92, 0.48, 0.21, 1]))],
        accessors=[
            dict(
                bufferView=0, componentType=5126, count=12, type='VEC3', min=[-1, -1, -1], max=[1, height, 1]
            )
        ],
        bufferViews=[dict(buffer=0, byteLength=len(data))],
        buffers=[dict(byteLength=len(data))],
    )
    header = json.dumps(doc).encode()
    header += b' ' * (-len(header) % 4)
    file.write_bytes(
        struct.pack('<4sIII4s', b'glTF', 2, 28 + len(header) + len(data), len(header), b'JSON')
        + header
        + struct.pack('<I4s', len(data), b'BIN\0')
        + data
    )
    return file.name


def coord(x, z):
    return [
        (x / 256 + 8) / 16 * 360 - 180,
        math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (z / 256 + 8) / 16)))),
    ]


def streets_fixture(path, third=False):
    def feature(kind, geo, **tags):
        return dict(type='Feature', properties=tags, geometry=dict(type=kind, coordinates=geo))

    a, b, c = [[0.001, -0.001], [0.005, -0.006], [0.009, -0.002]]
    ring = [[0.002, -0.003], [0.003, -0.003], [0.003, -0.004], [0.002, -0.003]]
    features = [
        feature('Point', b, stop=2, name='钟楼'),
        feature('Point', a, stop=1, name='古桥'),
        feature('LineString', [a, [b[0], a[1]], b, c], highway='primary', name='长街'),
        feature('Polygon', [ring], building='yes', **{'building:levels': '4'}),
        feature('Point', [0.004, -0.0012], natural='tree'),
    ]
    if third:
        features.append(feature('Point', c, stop=3, name='旧市'))
    write(path, dict(type='FeatureCollection', features=features, attribution='测试用几何体'))
    return path


def episode(root):
    f = create('本城', root, memory=True, series=root / 'empty')
    plan = read(f)
    ring = [coord(x, z) for x, z in [(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)]]
    area = write(
        root / 'area.json',
        dict(
            type='FeatureCollection',
            features=[
                dict(
                    properties=dict(adcode=1, name='本城'), geometry=dict(type='Polygon', coordinates=[ring])
                )
            ],
        ),
    )
    write(
        root / '地图.json',
        dict(
            current=dict(id='1', name='本城', coords=coord(60, 60)),
            provinceId=1,
            country=area,
            districts=area,
            footprints='足迹.json',
        ),
    )
    Image.new('RGB', (256, 256), '#5e9080').save(root / '地色.png')
    write(
        root / '地形.json',
        dict(
            w=100,
            h=100,
            x=8,
            y=8,
            size=256,
            zoom=4,
            gw=2,
            gh=2,
            dem=[0, 1, 2, 3],
            buildings=[[12, [[50, 50], [50, 70], [70, 70], [70, 50]]]],
        ),
    )
    write(root / '路网.json', dict(roads=[dict(cls='primary', path=[[20, 20], [60, 20], [60, 60]])]))
    write(root / '标注.json', dict(roads=[], landmarks=[]))
    route = read(root / '路线模型.json')
    del route['routeCamera']  # Full episodes really default to roam, even in a hand-written route.
    route['attribution'] = '测试用人工几何'
    for s, x, label in zip(route['stops'], [20, 60], ['古桥', '钟楼']):
        lon, lat = coord(x, x)
        s.update(lon=lon, lat=lat, label=label, flightSeconds=1.5, range=70)
    write(root / '路线模型.json', route)
    for n, shot in enumerate([*plan['match_cut'], *(s for s in plan['shots'] if 'model' in s)]):
        tetrahedron(root / shot['model'], 1 + 0.2 * n)
        shot.update(label=f'塔尖{n + 1}', credit='测试用几何体')
    plan['memory'] = dict(source='测试故事', mention='小船', return_cue='travel')
    rows = [
        ('memory', 0.08, 1.7, '我记得那只小船。', 'I remember that boat.'),
        ('intro', 2, 3.45, '欢迎来到本城。', 'Welcome.'),
        ('ask', 3.6, 5.2, '下一站想看哪座城？', 'Which city next?'),
        ('invite', 5.3, 6.2, '把地名留在评论里。', 'Leave a comment.'),
        ('shape', 6.4, 10.87, '沿着屋檐，看看三座塔。', 'Look at the three towers.'),
        ('region', 11, 11.92, '本城在山间。', 'We are in the hills.'),
        ('arrival', 12, 13.9, '桥头曾叫渡口。', 'The bridge was once a ferry.'),
        ('detail', 14, 15.9, '书院收藏着水墨画。', 'The school keeps a painting.'),
        ('travel', 16, 17.8, '那只小船运过木料。', 'The boat carried timber.'),
        ('closing', 18, 19.8, '你想去看画吗？', 'Would you visit?'),
    ]
    caps = [dict(id=k, start=a, end=b, text=t, en=e) for k, a, b, t, e in rows]
    tone(root / '终混.wav', 20)
    plan.update(
        blender=False,
        terms=['渡口'],
        voice_only='纯旁白.wav',
        mix_sha256=hashlib.sha256((root / '终混.wav').read_bytes()).hexdigest(),
    )
    tone(root / '纯旁白.wav', 20, rate=16000)
    write(
        root / '对齐字幕.json',
        dict(captions=caps, audio_sha256=hashlib.sha256((root / '纯旁白.wav').read_bytes()).hexdigest()),
    )
    plan['coverage'] = {
        key: dict(cue='detail', detail='收藏着水墨画', source='单元测试')
        for key in [*TOPICS, '绘画与工艺', '本地名片']
    }
    plan['coverage']['本地名片']['name'] = '书院'
    plan['coverage']['城名沿革'].update(
        cue='arrival', detail='曾叫渡口', steps=[dict(cue='arrival', text='渡口', mention='渡口')]
    )
    plan['ending']['credits'] = ['模型　测试']
    write(f, plan)
    return f


class RoamRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_new_project_does_not_invent_or_overwrite_material(self):
        f = create('本城', self.root, series=self.root / 'none')
        plan = read(f)
        self.assertNotIn('memory', plan)
        self.assertTrue(
            {'绘画与工艺', '学校', '本地名片', '地方诗文', '展馆与展品', '公共生活'}
            <= plan['coverage'].keys()
        )
        self.assertEqual(read(self.root / '路线模型.json')['routeCamera'], 'roam')
        write(f, {'user': True})
        with self.assertRaises(FileExistsError):
            create('别城', self.root, memory=True)
        self.assertEqual(read(f), {'user': True})

    def test_local_geojson_drives_the_street_model_and_orders_stops(self):
        project = self.root / 'project'
        source = streets_fixture(self.root / 'streets.geojson', third=True)
        heights = self.root / 'elevation.json'
        grid = dict(bounds=[0, -0.02, 0.02, 0], gw=2, gh=2, dem=[12, 13, 14, 15])
        write(heights, grid)
        f = create('本城', project, streets=source, elevation=heights, series=self.root / 'empty')
        route = read(project / '路线模型.json')
        self.assertEqual([s['label'] for s in route['stops']], ['古桥', '钟楼', '旧市'])
        self.assertIn('1 栋', route['attribution'])
        self.assertNotIn('平面', route['attribution'])
        self.assertEqual(route['streets_sha256'], hashlib.sha256(source.read_bytes()).hexdigest())
        self.assertEqual(read(f)['shots'][-1]['cue'], 'travel_2')
        self.assertEqual(read(project / '分句口播.json')['captions'][-2]['id'], 'travel_2')
        terrain = read(project / '地形.json')
        self.assertEqual(terrain['dem'], grid['dem'])
        self.assertEqual(terrain['buildings'][0][0], 12)
        self.assertEqual(len(terrain['trees']), 1)
        road = read(project / '路网.json')['roads'][0]
        self.assertEqual(road['path'][0], read(project / '标注.json')['landmarks'][1]['xz'])
        with Image.open(project / '地色.png') as image:
            self.assertEqual(max(image.size), 3072)
        write(heights, dict(grid, bounds=[1, 2, 3, 4]))
        with self.assertRaisesRegex(ValueError, '没有覆盖'):
            create('本城', self.root / 'invalid', streets=source, elevation=heights)
        self.assertFalse((self.root / 'invalid/本期.json').exists())

    def test_timing_keeps_the_three_cuts_on_the_next_speech_anchor(self):
        def plan():
            return dict(
                shots=[dict(start=0, map='intro'), dict(cue='arrival', map='local')],
                match_cut=[dict(label=str(i), model=f'{i}.glb') for i in range(3)],
            )

        for fps in (24, 30, 60):
            doc = plan()
            prepare(doc, {'arrival': 10.01}, fps)
            end = math.ceil(10.01 * fps)
            marks = [round(s['start'] * fps) for s in doc['shots'][1:-1]] + [end]
            self.assertEqual(end - marks[0], round(109 * fps / 24))
            if fps == 24:
                self.assertEqual([b - a for a, b in zip(marks, marks[1:])], [37, 34, 38])
        with self.assertRaisesRegex(ValueError, '全国地图'):
            prepare(plan(), dict(arrival=6), 24)
        with self.assertRaisesRegex(ValueError, 'match_cut'):
            prepare(dict(plan(), match_cut=[]), dict(arrival=12), 24)

    def test_audio_missing_first_phrase_and_bed_without_speech(self):
        dry = self.root / 'dry.wav'
        mix = self.root / 'mix.wav'
        cues = [dict(start=0.05, end=1), dict(start=1, end=1.99)]
        tone(dry)
        tone(mix, lead=0.55)
        with self.assertRaisesRegex(ValueError, '第 1 句无声'):
            check_voice(mix, cues)
        tone(mix, freq=487)
        with self.assertRaisesRegex(ValueError, '纯旁白'):
            check_voice(mix, cues, dry)
        tone(mix, rate=16000)
        self.assertGreater(check_voice(mix, cues, dry)['minimum_correlation'], 0.99)

    def test_story_must_be_spoken_and_return_after_the_map(self):
        rows = [dict(text=s) for s in ['小船。', '小船到本城。', '书院收藏水墨画。', '小船。', '再见。']]
        ids = dict(memory=0, intro=1, detail=2, returning=3, end=4)
        link = dict(cue='detail', name='书院', detail='收藏水墨画', source='馆藏目录')
        plan = dict(
            scope='excerpt',
            shots=[
                dict(role='memory', start=0),
                dict(map='intro', cue='intro'),
                dict(map='local', cue='detail'),
            ],
            memory=dict(source='作者叙述', mention='小船', return_cue='returning'),
            story_links=[link],
        )
        bind_story(plan, rows, ids, roam=True)
        for patch in [dict(name='学校'), dict(detail='书院'), dict(current_name='学院'), dict(source='')]:
            with self.assertRaises(ValueError):
                bind_story(dict(plan, story_links=[dict(link, **patch)]), rows, ids, roam=True)
        plan['memory']['return_cue'] = 'intro'
        with self.assertRaisesRegex(ValueError, '正文'):
            bind_story(plan, rows, ids, roam=True)
        with self.assertRaisesRegex(ValueError, '敏感'):
            screen({}, ['政治口号'])
        with self.assertRaisesRegex(ValueError, '本期'):
            screen(dict(forbidden_mentions=['remove']), ['Remove'])

    def test_invalid_geometry_and_missing_image_rights(self):
        bad = self.root / 'invalid.glb'
        bad.write_bytes(b'glTF')
        with self.assertRaisesRegex(ValueError, '完整'):
            read_glb(bad)
        with self.assertRaisesRegex(ValueError, 'evidence'):
            rights_review([dict(image='test.jpg', rights='licensed')])
        self.assertEqual(rights_review([dict(image='untitled')])[0]['status'], 'unverified')

    def test_detail_in_opening_alone_does_not_count_as_a_story_on_the_route(self):
        cues = [
            dict(text='这幅壁画画在船上。', start=0, end=1),
            dict(text='校门旁有小路。', start=2, end=3),
        ]
        shots = [dict(roam=True, station=0, start=2, end=3)]
        span = dict(start=0, end=3, detail='壁画画在船上')
        with self.assertRaisesRegex(ValueError, '正片路线'):
            narrated_footage('绘画', span, cues, shots)
        result = narrated_footage('学校', dict(span, detail='有小路'), cues, shots)
        self.assertEqual(result, dict(start=2, end=3, shots=[0]))
        cues[1]['text'] += cues[0]['text']
        self.assertEqual(narrated_footage('绘画', span, cues, shots)['start'], 2)

    def test_version_alias_cannot_share_another_edition(self):
        (self.root / 'v2').mkdir()
        alias = self.root / 'v1'
        alias.symlink_to('v2', target_is_directory=True)
        with self.assertRaisesRegex(ValueError, '版本号'):
            share_city_version(alias, self.root / 'wrong.zip')
        self.assertFalse((self.root / 'wrong.zip').exists())

    def test_preflight_rejects_an_unconnected_route_before_baking(self):
        f = episode(self.root)
        check_city_script(f, self.root / '对齐字幕.json')
        result = build_review(f, None, check_only=True)
        self.assertEqual(result['roam']['match_frames'], 109)
        self.assertEqual(result['roam']['models'], 5)
        self.assertEqual(result['spoken_on_route']['展馆与展品']['start'], 14)
        self.assertTrue(result['spoken_on_route']['学校']['shots'])
        self.assertFalse((self.root / 'latest').exists())
        original = read(f)
        write(f, dict(original, terms=['没有提过的名字']))
        with self.assertRaisesRegex(ValueError, '字幕中未找到'):
            build_review(f, None, check_only=True)
        write(f, original)
        write(self.root / '路网.json', dict(roads=[]))
        with self.assertRaisesRegex(ValueError, '实际路网'):
            build_review(f, None, check_only=True)

    def test_renaming_a_copy_does_not_create_a_second_shape(self):
        f = episode(self.root)
        one, two, _ = read(f)['match_cut']
        (self.root / two['model']).write_bytes((self.root / one['model']).read_bytes())
        with self.assertRaisesRegex(ValueError, '三个内容不同'):
            build_review(f, None, check_only=True)

    def test_full_edition_freezes_moves_and_renders_without_source_folder(self):
        f = episode(self.root)
        streets = streets_fixture(self.root / 'streets.geojson')
        inputs = self.root / 'vector'
        cli = [sys.executable, str(ROOT / 'scripts/production.py')]
        subprocess.run(
            [
                *cli,
                'city-plan',
                '本城',
                '--streets',
                streets,
                '--series',
                self.root / 'empty',
                '--output-dir',
                inputs,
            ],
            check=True,
        )
        write(f, dict(read(f), route3d='vector/路线模型.json'))
        self.assertIn('平面示意', read(inputs / '路线模型.json')['attribution'])
        edition = build_review(f, self.root / 'review').parent
        self.assertTrue(check(edition / 'delivery.json')['complete'])
        stats = read(edition / '城市前审核对.json')
        self.assertEqual(stats['audio']['cues'], 10)
        self.assertEqual(stats['roam']['models'], 5)
        track = read(edition / '运镜.json')
        self.assertTrue(track['cameras'])
        self.assertEqual(track['audit'][0]['samples'][0]['frame'], 0)
        self.assertTrue(all(sample['visible'] > 0 for s in track['audit'] for sample in s['samples']))
        self.assertTrue(any(sample['textures'] > 0 for s in track['audit'] for sample in s['samples']))
        props = json.loads((edition / 'timeline.js').read_text().split('=', 1)[1].strip().rstrip(';'))[
            'props'
        ]
        self.assertEqual(props['roam']['labels'], ['全市', '沿途街区', '地标细看'])
        self.assertTrue(props['credits']['cards'][0]['file'].endswith('.cover.jpg'))
        self.assertTrue((edition / 'media' / props['credits']['cards'][0]['file']).is_file())
        self.assertEqual([s['role'] for s in props['shots'][:5]], ['memory', None, 'match', 'match', 'match'])
        self.assertTrue(all(s['roam'] for s in props['shots'] if s.get('station') is not None))
        self.assertEqual(len(props['routeStops']), 2)
        self.assertEqual(track['audit'][-1]['samples'][-1]['progress'], 1)
        self.assertIn('纯旁白.wav', read(edition / 'city-edition.json')['hashes'])
        self.assertIn('media/districts.glb', read(edition / 'city-edition.json')['hashes'])
        (edition / 'foreign.txt').write_text('unrelated file')
        archive = share_city_version(edition, self.root / 'review.zip')
        copied = self.root / 'movable' / edition.name
        with zipfile.ZipFile(archive) as bundle:
            self.assertNotIn('foreign.txt', bundle.namelist())
            bundle.extractall(copied)
        (self.root / 'review').rename(self.root / 'hidden')
        self.assertTrue(check(copied / 'delivery.json')['complete'])
        release = self.root / 'export'
        subprocess.run([*cli, 'city-render', str(copied), '--output-dir', str(release)], check=True)
        output = release / edition.name
        result = read(output / '成片核对.json')
        self.assertEqual(result['compared'], stats['roam']['frames'])
        self.assertGreater(result['sound']['windows'], 0)
        self.assertTrue(check(output / '三维漫游/delivery.json')['complete'])
        self.assertFalse(any(x.is_symlink() for x in output.rglob('*')))
        movie = output / result['filename']
        self.assertEqual(hashlib.sha256(movie.read_bytes()).hexdigest(), result['sha256'])
        promoted = output / 'release.json'
        revise(output / '三维漫游/delivery.json', promoted, [], '交付指定版本', promote=True)
        doc = read(promoted)
        self.assertEqual(doc['artifacts']['video']['sha256'], result['sha256'])
        self.assertIn('city_audit', doc['required'])
        issues = check(promoted)['errors']
        self.assertIn('poster_16x9: missing artifact', issues)
        self.assertFalse(any('city_audit:' in s for s in issues))
        # A different video with its own correct hash must not pass the edition check.
        wrong = output / '错误版本.mp4'
        wrong.write_bytes(b'wrong edition')
        doc['artifacts']['video'] = dict(
            path=wrong.name, sha256=hashlib.sha256(wrong.read_bytes()).hexdigest()
        )
        write(promoted, doc)
        self.assertIn('city_audit: 城市正片与所选三维版本不一致', check(promoted)['errors'])
        subprocess.run([*cli, 'city-verify', str(copied), str(movie)], check=True)
        (copied / '运镜.json').write_text('{}')
        failed = subprocess.run(
            [*cli, 'city-verify', str(copied), str(movie)], capture_output=True, text=True
        )
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn('版本文件已改变', failed.stderr)
