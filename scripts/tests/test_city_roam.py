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
from city_blender import executable as blender
from city_cycles import settings
from city_editorial import TOPICS
from city_plan import create
from city_production import build_review, check_city_script
from city_roam import (
    attach_camera,
    bind_story,
    flight_settings,
    join_next,
    check_voice,
    credit_tracks,
    narrated_footage,
    prepare,
    read_glb,
    rights_review,
    screen,
    street_models,
)
from preview_versions import share_city_version
from revise_delivery import create as revise
from city_scale import measure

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
        feature('Point', [0.0035, -0.0011], highway='street_lamp'),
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
    # This fixture represents the original unanchored edit with three tetrahedra.
    plan.pop('series_standard')
    plan.pop('pacing')
    detail = next(s for s in plan['shots'] if s.get('cue') == 'detail')
    for key in ('featured_view', 'cycles', 'scale_note'):
        detail.pop(key)
    plan.pop('match_arcs')
    for view in plan['match_cut']:
        view.pop('cue')
    plan['memory'] = dict(source='测试故事', mention='小船', return_cue='travel')
    rows = [
        ('memory', 0.08, 1.7, '我记得那只小船。', 'I remember that boat.'),
        ('intro', 2, 3.45, '欢迎来到本城。', 'Welcome.'),
        ('ask', 3.6, 5.2, '下一站想看哪座城？', 'Which city next?'),
        ('invite', 5.3, 6.2, '把地名留在评论里。', 'Leave a comment.'),
        ('shape', 6.4, 10.87, '沿着屋檐，看看三座塔。', 'Look at the three towers.'),
        ('region', 11, 11.92, '本城在山间。', 'We are in the hills.'),
        ('arrival', 12, 13.9, '桥头曾叫渡口。明代洪水淹桥。本地人阿林修桥。鱼饼外脆。', 'Lin rebuilt the bridge. Try the fish cakes.'),
        ('detail', 14, 15.9, '书院收藏着水墨画。江城大学教造船。市博物馆的瓷瓶有花纹。', 'See the college and museum vase.'),
        ('travel', 16, 17.8, '那只小船运过木料。诗人李白写《静夜思》，床前明月光。', 'A timber boat and a poem by Li Bai.'),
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
    plan['coverage'].update(
        历史事件=dict(cue='arrival', name='洪水', era='明代', detail='淹桥', source='测试'),
        吃=dict(cue='arrival', name='鱼饼', detail='外脆', source='测试'),
        学校=dict(cue='detail', name='江城大学', detail='教造船', source='测试'),
        展馆与展品=dict(cue='detail', name='市博物馆', exhibit='瓷瓶', detail='有花纹', source='测试'),
        地方诗文=dict(cue='travel', name='李白', work='静夜思', quote='床前明月光', detail='诗人', source='测试'),
        人物与文艺=dict(cue='arrival', name='阿林', relation='本地人', detail='修桥', source='测试'),
    )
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
        self.assertEqual(plan['intro_style'], 'relief')
        self.assertIs(plan['allow_stills'], False)
        self.assertEqual(plan['shots'][1], dict(cue='region', map='region', role='overview'))
        self.assertEqual(read(self.root / '路线模型.json')['street_models'], [])
        self.assertEqual(len(plan['match_arcs']), 2)
        self.assertEqual([s['cue'] for s in plan['match_cut']], ['shape_1', 'shape_2', 'shape_3'])
        self.assertEqual([c['id'] for c in read(self.root/'分句口播.json')['captions']][2:5],
                         ['shape_1', 'shape_2', 'shape_3'])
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
        self.assertEqual(len(terrain['streetLights']), 1)
        self.assertIs(terrain['streetscape'], True)
        self.assertIn('停放车辆为示意', route['attribution'])
        self.assertLess(terrain['streetLights'][0][0], terrain['trees'][0][0])
        road = read(project / '路网.json')['roads'][0]
        self.assertEqual(road['path'][0], read(project / '标注.json')['landmarks'][1]['xz'])
        with Image.open(project / '地色.png') as image:
            self.assertEqual(max(image.size), 3072)
        write(heights, dict(grid, bounds=[1, 2, 3, 4]))
        with self.assertRaisesRegex(ValueError, '没有覆盖'):
            create('本城', self.root / 'invalid', streets=source, elevation=heights)
        self.assertFalse((self.root / 'invalid/本期.json').exists())

    def test_full_roam_uses_scenes_unless_the_plan_explicitly_allows_stills(self):
        f = episode(self.root)
        plan = read(f)
        plan['shots'].append(dict(image='photo.jpg'))
        plan.pop('allow_stills')
        write(f, plan)
        with self.assertRaisesRegex(ValueError, 'allow_stills'):
            check_city_script(f, self.root / '对齐字幕.json')
        with self.assertRaisesRegex(ValueError, 'allow_stills'):
            build_review(f, None, check_only=True)
        write(f, dict(plan, allow_stills='false'))
        with self.assertRaisesRegex(ValueError, 'allow_stills'):
            check_city_script(f, self.root / '对齐字幕.json')
        write(f, dict(plan, allow_stills=True))
        check_city_script(f, self.root / '对齐字幕.json')

    def test_film_view_switch_requires_a_boolean(self):
        f = episode(self.root)
        route = self.root / '路线模型.json'
        spec = read(route)
        for invalid in [None, 0, 'false']:
            write(route, dict(spec, film_view_switch=invalid))
            with self.assertRaisesRegex(ValueError, 'film_view_switch'):
                build_review(f, None, check_only=True)
        for enabled in (True, False):
            write(route, dict(spec, film_view_switch=enabled))
            self.assertTrue(build_review(f, None, check_only=True)['roam'])

    def test_registered_sites_use_terrain_coordinates_and_deduplicate_geometry(self):
        f = episode(self.root)
        model = tetrahedron(self.root / 'site.glb', 5)
        site = dict(label='建筑', xz=[41, 35], scale=.2, model=model, credit='人工测试', rights='original')
        spec = dict(street_models=[site, dict(site, xz=[90, 30], yaw=.2)])
        terrain = read(self.root / '地形.json')
        assets = {}
        items = street_models(spec, self.root, terrain, assets)
        self.assertEqual(len(assets), 1)
        self.assertEqual(items[0]['file'], items[1]['file'])
        self.assertEqual([row['yaw'] for row in items], [0, .2])
        self.assertEqual(items[1]['xz'], [90, 30])
        route = self.root / '路线模型.json'
        write(route, dict(read(route), **spec))
        self.assertEqual(build_review(f, None, check_only=True)['roam']['street_models'], 2)
        with self.assertRaisesRegex(ValueError, 'city_glb'):
            street_models(dict(spec, city_glb='existing.glb'), self.root, terrain, assets)
        for change in [dict(scale=0), dict(yaw=float('nan')), dict(xz=[1]), dict(xz=[41, 101]), dict(credit=''),
                       dict(clearance_m=-.1), dict(clearance_m=True), dict(clearance_m=math.inf)]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, '街区地标'):
                street_models(dict(street_models=[dict(site, **change)]), self.root, terrain, assets)

    def test_preflight_counts_only_unique_glb_sources_across_roles(self):
        f = episode(self.root)
        plan = read(f)
        route = self.root / '路线模型.json'
        spec = read(route)
        models = [self.root / s['model'] for s in plan['match_cut'] + plan['shots'] if 'model' in s]
        copy = self.root / '副本.glb'
        copy.write_bytes(models[0].read_bytes())
        site = self.root / '建筑.glb'
        tetrahedron(site, 3.141592653589793)
        tetrahedron(self.root / '未使用.glb', 10)
        entry = dict(label='测试', xz=[20, 20], scale=1, credit='测试', rights='original')
        write(route, dict(spec, street_models=[dict(entry, model=p.name) for p in (site, copy)]))
        summary = build_review(f, None, check_only=True)['roam']['source_glbs']
        total = sum(p.stat().st_size for p in models)
        self.assertTrue(summary['generated_street_excluded'])
        self.assertEqual(summary['unique_files'], len(models) + 1)
        self.assertEqual(summary['unique_bytes'], total + site.stat().st_size)
        self.assertEqual(len(summary['largest']), 5)
        self.assertEqual(summary['largest'][0], dict(name=site.name, bytes=site.stat().st_size))
        self.assertTrue(all(Path(row['name']).name == row['name'] for row in summary['largest']))

        for street, extra in [(copy, 0), (site, site.stat().st_size)]:
            with self.subTest(city_glb=street.name):
                write(route, dict(spec, city_glb=street.name))
                summary = build_review(f, None, check_only=True)['roam']['source_glbs']
                self.assertFalse(summary['generated_street_excluded'])
                self.assertEqual(summary['unique_bytes'], total + extra)
                self.assertEqual(summary['unique_files'], len(models) + bool(extra))

    def test_height_uses_ground_datum_and_parent_transforms_not_scene_span(self):
        file = self.root / 'site.glb'
        tetrahedron(file, 5)
        doc = read_glb(file)
        # A buried foundation extends down to -1. A tall unrelated mesh is outside the survey.
        doc['nodes'] = [
            dict(children=[1], translation=[0, 2, 0], scale=[1, 2, 1]),
            dict(mesh=0, name='hall'),
            dict(mesh=0, scale=[1, 40, 1]),
        ]
        doc['scenes'][0]['nodes'] = [0, 2]
        result = measure(file, doc, dict(node='hall', height_m=24), 2)
        self.assertEqual(result['measured_m'], 24)
        doc['nodes'][1]['rotation'] = [math.sqrt(.5), 0, 0, math.sqrt(.5)]
        # Rotation around X projects -Z onto Y, then apply scale and translation.
        self.assertEqual(measure(file, doc, dict(node='hall', height_m=4))['measured_m'], 4)
        doc['nodes'][0] = dict(children=[1], matrix=[1,0,0,0, 0,1,0,0, 0,0,1,0, 0,7,0,1])
        self.assertEqual(measure(file, doc, dict(node='hall', height_m=8))['measured_m'], 8)
        with self.assertRaisesRegex(ValueError, '地上高度'):
            measure(file, doc, dict(node='hall', height_m=7))
        with self.assertRaisesRegex(ValueError, '唯一'):
            measure(file, doc, dict(node='tree', height_m=8))
        with self.assertRaisesRegex(ValueError, '偏差'):
            measure(file, doc, dict(height_m=8, tolerance_m=-1))
        spec = dict(street_models=[dict(label='校高', model=file.name, credit='测试', xz=[1,1],
                                       scale=.1, height_check=dict(height_m=5))])
        terrain = dict(w=10, h=10, metresPerUnit=10)
        item = street_models(spec, self.root, terrain, {})[0]
        self.assertEqual(item['height_check']['measured_m'], 5)
        with self.assertRaisesRegex(ValueError, '地上高度'):
            street_models(spec, self.root, dict(terrain, metresPerUnit=1), {})

    def test_cycles_tuning_and_placement_are_checked_before_rendering(self):
        for bad in [True, None, {'samples': True}, {'samples': 2.5}, {'samples': 0}, {'width': 321},
                    {'exposure': math.nan}, {'light_scale': -1}, {'soft_radius': 101}, {'command': ''}]:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'cycles'):
                settings(bad)
        f = episode(self.root)
        plan = read(f)
        shot = next(s for s in plan['shots'] if s.get('cue') == 'detail')
        shot['cycles'] = {}
        write(f, plan)
        with self.assertRaisesRegex(ValueError, 'cycles'):
            build_review(f, None, check_only=True)
        shot.update(poses=[[0, .1, 0, 0, .1, 6], [0, .1, 0, .16, .1, 5]],
                    height_check=dict(height_m=1.8))
        write(f, plan)
        report = build_review(f, None, check_only=True)['roam']
        self.assertEqual(report['height_checks'][0]['measured_m'], 1.8)
        self.assertEqual(report['cycles_shots'], 1)
        self.assertEqual(report['cycles_frames'], 48)
        self.assertFalse((self.root / '.cycles').exists())
        plan['match_cut'][0]['cycles'] = {}
        write(f, plan)
        with self.assertRaisesRegex(ValueError, 'cycles'):
            build_review(f, None, check_only=True)

    def test_height_only_uses_referenced_vertices_in_the_embedded_buffer(self):
        file = self.root / 'shared.glb'
        tetrahedron(file, 5)
        doc = read_glb(file)
        # The same in-memory buffer is shared between two draws. Reserve its
        # last bytes for the index list of a submesh with apex y=1.
        buf = bytearray(file.read_bytes())
        buf[-4:] = bytes([0, 1, 2, 0])
        file.write_bytes(buf)
        doc['accessors'].append(dict(bufferView=0, byteOffset=140, count=3, componentType=5121, type='SCALAR'))
        doc['meshes'][0]['primitives'][0]['indices'] = 1
        doc['nodes'][0]['translation'] = [0, 2, 0]
        self.assertEqual(measure(file,doc,dict(height_m=7))['measured_m'],7)
        buf[-4] = 4
        file.write_bytes(buf)
        self.assertEqual(measure(file,doc,dict(height_m=1))['measured_m'],1)
        doc['bufferViews'][0]['byteOffset'] = -8
        with self.assertRaisesRegex(ValueError,'顶点数据'):
            measure(file,doc,dict(height_m=1))
        doc['bufferViews'][0]['byteOffset'] = 0
        file.write_bytes(buf[:-1])
        with self.assertRaisesRegex(ValueError,'内嵌顶点'):
            measure(file,doc,dict(height_m=1))

    def test_camera_rejects_coercible_and_malformed_inputs(self):
        pose = [1, 3, 2, .2, .3, 4]
        for spec in [dict(poses=None),dict(moves=None),dict(views=None),
                     dict(poses=[pose, [True, *pose[1:]]]),dict(views=[['1', *pose[1:]]])]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                attach_camera(spec, {}, {}, 24)

    def test_street_camera_lands_on_the_same_facade_as_the_following_shot(self):
        site = dict(label='台', scale=.2, xz=[34,15], yaw=math.pi/2)
        match = dict(label='台', origin=[3,1,-10])
        start = [8,1,1,0,1,54]
        shot = dict(poses=[start, start], moves=[dict(pose=[12,1,41,-3,.5,20])])
        detail = dict(model='next.glb', poses=[[5,6,-7,0,.133,50], start])
        landing = join_next(shot, detail, [site], match, lambda x, z: 4)
        self.assertEqual(shot['poses'][0], start)
        self.assertEqual(shot['poses'][1], landing['pose'])
        for actual, expected in zip(landing['pose'], [34.6,5,14.6,-3*math.pi/2,.133,10]):
            self.assertAlmostEqual(actual, expected)
        for invalid in [dict(label='另一个'), dict(match, origin=[0,0]), dict(match, origin=[0,0,math.nan])]:
            with self.assertRaisesRegex(ValueError, 'join_next'):
                join_next(shot, detail, [site], invalid, lambda x, z: 4)
        f = episode(self.root)
        plan = read(f)
        for item in plan['shots']:
            if item.get('cue') in ('arrival','detail'):
                item['poses'] = [start, start]
            if item.get('cue') == 'arrival':
                item['join_next'] = match
            if item.get('cue') == 'detail':
                item['water_y'] = 0
        write(f, plan)
        spec = self.root/'路线模型.json'
        model = tetrahedron(self.root/'test.glb', 5)
        write(spec, dict(read(spec), street_models=[dict(site,model=model,credit='测试',rights='original')]))
        result = build_review(f, None, check_only=True)['roam']
        self.assertEqual(result['site_joins'][0]['frame'], 335)
        next(s for s in plan['shots'] if s.get('cue') == 'detail')['water_y'] = False
        write(f, plan)
        with self.assertRaisesRegex(ValueError, 'water_y'):
            build_review(f, None, check_only=True)

    def test_city_entry_uses_the_street_or_a_registered_model_before_the_first_stop(self):
        f = episode(self.root)
        plan = read(f)
        index = next(i for i, s in enumerate(plan['shots']) if s.get('cue') == 'region')
        legacy = dict(cue='region', map='region')

        def report():
            write(f, plan)
            return build_review(f, None, check_only=True)['roam']

        generated = report()
        self.assertTrue(generated['overview'])
        self.assertEqual(generated['models'], 5)
        plan['shots'][index] = legacy
        self.assertFalse(report()['overview'])  # The legacy district map remains available.
        aerial = dict(cue='region', role='overview', label='本城', credit='测试用几何体',
                      model=tetrahedron(self.root / 'core.glb', 5))
        plan['shots'][index] = aerial
        with self.assertRaisesRegex(ValueError, '起止机位'):
            report()
        aerial['poses'] = [[30, 1, 30, 0, .68, 114], [20, 1, 20, .16, .72, 80]]
        custom = report()
        self.assertEqual(custom.pop('source_glbs')['unique_files'],
                         generated.pop('source_glbs')['unique_files'] + 1)
        self.assertEqual(custom, generated)
        plan['shots'].insert(index + 1, dict(start=11.5, map='region', role='overview'))
        with self.assertRaisesRegex(ValueError, '一个镜头'):
            report()
        plan['shots'].pop(index + 1)
        plan['shots'][index] = legacy
        detail = next(s for s in plan['shots'] if s.get('cue') == 'detail')
        detail.update(role='overview', poses=aerial['poses'])
        with self.assertRaisesRegex(ValueError, '首站之前'):
            report()

    def test_featured_scene_requires_one_named_model_and_two_valid_poses(self):
        f = episode(self.root)
        plan = read(f)
        detail = next(s for s in plan['shots'] if s.get('cue') == 'detail')
        poses = [[0, .2, 0, 0, .4, 8], [0, .1, 0, .2, .3, 7]]
        view = dict(label='钟楼', poses=poses)
        for invalid, error in [
            (None, '入口名'),
            (dict(view, label='   '), '入口名'),
            (dict(view, label='塔' * 11), '入口名'),
            (dict(view, poses=poses[:1]), '两个机位'),
            (dict(view, poses=[poses[0], [0, 1, 2, 3, 4, 0]]), '相机'),
        ]:
            with self.subTest(view=invalid), self.assertRaisesRegex(ValueError, error):
                detail['featured_view'] = invalid
                write(f, plan)
                build_review(f, None, check_only=True)
        plan['forbidden_mentions'] = ['特色钟楼']
        detail['featured_view'] = dict(view, label='特色钟楼')
        write(f, plan)
        with self.assertRaisesRegex(ValueError, '禁用表述'):
            build_review(f, None, check_only=True)
        detail['featured_view'] = view
        plan['shots'][0]['featured_view'] = view
        write(f, plan)
        with self.assertRaisesRegex(ValueError, '一个 featured_view'):
            build_review(f, None, check_only=True)
        del plan['shots'][0]['featured_view']
        del detail['featured_view']
        street = next(s for s in plan['shots'] if s.get('map') == 'local')
        for unsupported in (street, plan['match_cut'][0]):
            with self.subTest(shot=unsupported), self.assertRaisesRegex(ValueError, 'featured_view'):
                unsupported['featured_view'] = view
                write(f, plan)
                build_review(f, None, check_only=True)
            del unsupported['featured_view']

    def test_tour_preview_rejects_an_existing_directory_other_outputs_or_a_static_route(self):
        f = episode(self.root)
        dest = self.root / '互动试逛'
        with self.assertRaisesRegex(ValueError, '新目录'):
            build_review(f, None, tour_preview=self.root)
        for options in [dict(output=self.root/'review'), dict(output=None, check_only=True),
                        dict(output=None, cycles_proof=self.root/'proof')]:
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, '分别生成'):
                build_review(f, tour_preview=dest, **options)
        route = self.root / '路线模型.json'
        write(route, dict(read(route), routeCamera='stable'))
        with self.assertRaisesRegex(ValueError, '互动试逛需要三维漫游路线'):
            build_review(f, None, tour_preview=dest)
        self.assertFalse(dest.exists())

    def test_interactive_first_look_keeps_the_real_models_without_rendering_frames(self):
        f = episode(self.root)
        plan = read(f)
        shot = next(s for s in plan['shots'] if s.get('cue') == 'detail')
        shot.update(poses=[[0, .1, 0, 0, .1, 6], [0, .1, 0, .25, .1, 5]],
                    featured_view=dict(label=' 钟楼 ', poses=[[0, .2, 0, 0, .4, 8], [0, .1, 0, .2, .3, 7]]),
                    cycles=dict(width=320, samples=1))
        write(f, plan)
        dest = self.root / '互动试逛'
        cli = [sys.executable, str(ROOT/'scripts/production.py'), 'city-review', f, '--tour-preview', dest]
        subprocess.run(cli, check=True)
        self.assertTrue((dest / 'index.html').is_file())
        props = json.loads((dest / 'timeline.js').read_text().split('=', 1)[1].strip().rstrip(';'))['props']
        self.assertIs(props['roam']['tourPreview'], True)
        self.assertNotIn('captions', props)
        self.assertNotIn(str(self.root), (dest/'timeline.js').read_text())
        overview = next(s for s in props['shots'] if s.get('role') == 'overview')
        self.assertEqual(overview['model'], 'street.glb')
        self.assertFalse(overview.get('region'))
        self.assertEqual(overview['credit'], props['roam']['attribution'])
        self.assertEqual(overview['last'], props['routeStops'][0]['first'])
        detail = next(s for s in props['shots'] if s.get('cycles'))
        self.assertEqual(detail['poses'], shot['poses'])
        self.assertEqual(detail['featuredView'], dict(shot['featured_view'], label='钟楼'))
        scripts = {p.name for p in (dest / 'media').iterdir()}
        meshes = {s['model']+'.js' for s in props['shots'] if s.get('model') and not s.get('region')}
        self.assertEqual(scripts, meshes | {'street.glb.js', 'districts.glb.js', 'roam-view.js'})
        self.assertFalse(any(p.is_symlink() for p in dest.rglob('*')))
        self.assertFalse((self.root/'.cycles').exists())
        self.assertFalse((dest/'delivery.json').exists())
        self.assertFalse((self.root/'latest').exists())
        self.assertFalse(list(self.root.glob('.city-review-*')))

    @unittest.skipUnless(blender(), 'Requires Blender')
    def test_cycles_sample_command_uses_real_blender_and_repairs_damaged_frame(self):
        f = episode(self.root)
        plan = read(f)
        shot = next(s for s in plan['shots'] if s.get('cue') == 'detail')
        shot.update(poses=[[0, .1, 0, 0, .1, 6], [0, .1, 0, .25, .1, 5]],
                    cycles=dict(width=320, samples=1))
        write(f, plan)
        cli = [sys.executable, str(ROOT/'scripts/production.py'), 'city-review', f, '--cycles-proof']
        subprocess.run([*cli, self.root/'proof'], check=True)
        item = read(self.root/'proof/frames.json')['samples'][0]
        self.assertEqual([x['frame'] for x in item['frames']], [336, 360, 383])
        for frame in item['frames']:
            with Image.open(self.root/'proof'/frame['file']) as img:
                self.assertEqual(img.size, (320, 180))
        cache = self.root/'.cycles'/item['key']
        self.assertGreater((cache/'scene.blend').stat().st_size, 1000)
        saved = (cache/'000000.jpg').stat().st_mtime_ns
        (cache/'000024.jpg').write_bytes(b'broken')
        subprocess.run([*cli, self.root/'repair'], check=True)
        self.assertEqual(saved, (cache/'000000.jpg').stat().st_mtime_ns)
        self.assertTrue((cache/'000024.jpg').read_bytes().startswith(b'\xff\xd8'))
        (cache/'scene.blend').unlink()
        restored = (cache/'000024.jpg').stat().st_mtime_ns
        subprocess.run([*cli, self.root/'rebuild'], check=True)
        self.assertGreater((cache/'scene.blend').stat().st_size, 1000)
        self.assertEqual(restored, (cache/'000024.jpg').stat().st_mtime_ns)
        self.assertFalse((self.root/'latest').exists())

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

    def test_spoken_cuts_align_to_the_three_curves(self):
        f = create('本城', self.root, series=self.root / 'none')
        plan = read(f)
        for i, shot in enumerate(plan['match_cut']):
            shot['label'] = f'测试{i}'
        write(f, plan)
        marks = dict(shape_1=5.08, shape_2=6.21, shape_3=8.04, region=10.3)
        prepare(plan, marks, 24)
        a, b, c = plan['shots'][1:4]
        self.assertEqual([round(s['start']*24) for s in (a,b,c)], [122,150,193])
        self.assertEqual(a['arcIn'], 'flight')
        self.assertEqual(a['arcOut'], b['arcIn'])
        self.assertEqual(b['arcOut'], c['arcIn'])
        with self.assertRaisesRegex(ValueError, '旁白顺序'):
            prepare(read(f), dict(marks,shape_2=9), 24)
        with self.assertRaisesRegex(ValueError, '口播 cue'):
            prepare(read(f), dict(region=11), 24)
        with self.assertRaisesRegex(ValueError, '交接弧'):
            prepare(dict(read(f),match_arcs=[[600,400,200],[300,50,160]]),marks,24)
        with self.assertRaisesRegex(ValueError, 'match_arcs'):
            prepare(dict(read(f), match_arcs=None), marks, 24)
        flight = dict(flight={'cue':'city', 'seal':'古城'})
        opening = dict(start=5, end=15)
        self.assertEqual(flight_settings(flight,opening,{'city':9})['depart'], .4)
        with self.assertRaisesRegex(ValueError, '全国地图内'):
            flight_settings(flight,opening,{'city':20})

    def test_flight_projection_and_visible_edge_agree_on_the_cut(self):
        subprocess.run(['node', '--input-type=module', '-e', """
          import assert from 'node:assert/strict';
          import {framing, sag, arcCoverage} from './assets/city-story/flight-geometry.mjs';
          const start = [4, .05, 6];
          for (const dest of [[1,.18,8],[5,.18,0],[4,.02,0],[4,.03,9],[9,.12,6]]) {
            const {center, axis:[x,y,z], width, slope} = framing(start, dest, 1, .45);
            for (const [i, pt] of [start,dest].entries()) {
              const [a,b,c] = pt.map((n,j) => n-center[j]);
              const u = 640 + (a*z-c*x)/slope*1280/width;
              const v = 360 + ((a*x+c*z)*y/slope-b*slope)*1280/width;
              assert.ok(Math.abs(u-(100+i*1080)) < .001 && Math.abs(v-460) < .001);
            }
          }
          assert.ok(Math.abs(460-sag(.5)-232) < .001);
          const frame = {width:1280, height:720, data:new Uint8Array(1280*720*4)};
          assert.equal(arcCoverage(frame, 'flight'), 0);
          for (let x=100; x<=1180; x++) {
            const y = Math.round(460-sag((x-100)/1080));
            frame.data[(y*1280+x)*4] = 255;
          }
          assert.equal(arcCoverage(frame, 'flight'), 1);
          assert.equal(arcCoverage(frame, [540,252,480]), 0);
        """], cwd=ROOT, check=True)

    def test_city_subjects_require_named_examples_spoken_inside_the_route(self):
        f = episode(self.root)
        draft = self.root / '对齐字幕.json'
        plan = read(f)
        for topic, patch, message in [
            ('历史事件', None, '历史事件'),
            ('历史事件', dict(era='清代'), 'era'),
            ('吃', dict(name=''), '地方小吃'),
            ('学校', dict(name='书院'), '大学'),
            ('展馆与展品', dict(name='书院'), '博物馆'),
            ('展馆与展品', dict(exhibit='银壶'), 'exhibit'),
            ('展馆与展品', dict(detail='瓷'), 'detail'),
            ('地方诗文', dict(name='杜甫'), '诗人'),
            ('地方诗文', dict(work=''), 'work'),
            ('地方诗文', dict(quote='其他原文'), 'quote'),
            ('人物与文艺', dict(name=''), '代表人物'),
            ('人物与文艺', dict(relation='在此任职'), 'relation'),
            ('地方诗文', dict(through='closing'), '正文'),
            ('吃', dict(cue='intro', through='arrival'), '正文'),
        ]:
            with self.subTest(topic=topic, patch=patch), self.assertRaisesRegex(ValueError, message):
                coverage = dict(plan['coverage'])
                original = coverage.pop(topic)
                if patch is not None:
                    coverage[topic] = dict(original, **patch)
                write(f, dict(plan, coverage=coverage))
                check_city_script(f, draft)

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
        self.assertTrue(result['spoken_on_route']['展馆与展品']['mentions']['exhibit']['shots'])
        self.assertEqual(result['spoken_on_route']['地方诗文']['mentions']['quote']['start'], 16)
        self.assertFalse((self.root / 'latest').exists())
        original = read(f)
        write(f, dict(original, terms=['没有提过的名字']))
        with self.assertRaisesRegex(ValueError, '字幕中未找到'):
            build_review(f, None, check_only=True)
        write(f, original)
        write(self.root / '路网.json', dict(roads=[]))
        with self.assertRaisesRegex(ValueError, '实际路网'):
            build_review(f, None, check_only=True)

    def test_credit_tracks_overlap_during_dissolve_and_stop_on_final_frame(self):
        cards = [dict(file='a'), dict(file='b'), dict(file='still')]
        credits = dict(start=5.2, secondsPerCard=3.15, end=14.65, cards=cards)
        credit_tracks(credits, [dict(roam=True, roamPoster=f) for f in ('b','a')], 24)
        self.assertEqual([card['shot'] for card in cards[:2]], [1,0])
        self.assertEqual(cards[0]['first']+cards[0]['frames'], 216)
        self.assertLess(cards[1]['first'], 216)
        self.assertNotIn('video',cards[2])
        cards[2] = dict(file='a')
        credit_tracks(credits, [dict(roam=True,roamPoster='a')], 24)
        self.assertEqual(cards[2]['first']+cards[2]['frames'], math.ceil(14.65*24))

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
        edition = build_review(f, self.root / 'review', bake_video=True).parent
        self.assertTrue(check(edition / 'delivery.json')['complete'])
        stats = read(edition / '城市前审核对.json')
        self.assertEqual(stats['audio']['cues'], 10)
        self.assertEqual(stats['roam']['models'], 5)
        self.assertTrue(stats['roam']['overview'])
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
        card = props['credits']['cards'][0]
        self.assertTrue((edition / 'media' / card['video']).is_file())
        self.assertIn('media/' + card['video'], read(edition / 'city-edition.json')['hashes'])
        self.assertEqual(props['shots'][card['shot']]['roamPoster'], card['file'])
        self.assertEqual(card['first']+card['frames'], math.ceil(props['duration']*props['fps']))
        self.assertEqual([s['role'] for s in props['shots'][:5]], ['memory', None, 'match', 'match', 'match'])
        self.assertIn('relief',props['shots'][1])
        self.assertNotIn('starlight',props['shots'][1])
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
