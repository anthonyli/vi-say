# SPDX-License-Identifier: Apache-2.0
"""Regression checks for the HTML-only city path. No renderer or external media."""
import base64
import gzip
import io
import json
from pathlib import Path
import re
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_city_roam import episode, read, tetrahedron, tone, write
from check_delivery import check
from city_live_assets import Store, audio_track, guide_fragment, json_script
from city_live import generated_street, read_traffic, timeline
from city_production import build_review


class TestCityLive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def test_region_uses_offline_boundary_codes(self):
        from city_live import bind_districts
        doc = dict(live=dict(districts=[dict(id=381), dict(id=296)]),
                   shots=[dict(region=True, districtCode='296'), dict(region=True), dict()])
        bind_districts(doc)
        self.assertEqual(doc['shots'][0]['district'], 1)
        self.assertNotIn('district', doc['shots'][1])
        doc['shots'][0]['districtCode'] = '404'
        with self.assertRaisesRegex(ValueError, '404'):
            bind_districts(doc)

    def test_review_defaults_to_one_portable_html(self):
        source = episode(self.root)
        scene = tetrahedron(self.root / 'Town.glb', 2.4)
        guide = self.root / 'guide.html'
        guide.write_text('<article><a href="#city">地图</a></article>')
        write(self.root / 'options.json', dict(scene=scene, guide=guide.name))
        write(source, dict(read(source), realtime='options.json'))

        def bundle(path):
            path.write_text('window.started=true;')

        with patch('city_live.build_program', side_effect=bundle), \
                patch('city_production.subprocess.run', side_effect=AssertionError('unwanted renderer')), \
                patch('city_production.cycles_environment', side_effect=AssertionError('unwanted Cycles')):
            page = build_review(source, self.root / 'review')
        self.assertTrue(check(page.parent / 'delivery.json')['complete'])
        report = read(page.parent / '城市前审核对.json')
        self.assertEqual(report['mode'], 'realtime-html')
        self.assertEqual(report['bytes'], page.stat().st_size)
        self.assertFalse((page.parent / 'media').exists())
        self.assertFalse(list(self.root.rglob('*.mp4')))
        html = page.read_text()
        for marker in ('<video', '.mp4', 'roamPoster', 'src="./media/', str(self.root)):
            self.assertNotIn(marker, html)
        # The portable page embeds the original review controls' styles before
        # the WebGL overrides, with a single mount point for ReviewTimeline.
        shell = Path(__file__).resolve().parents[2] / 'assets/remotion/review-player.html'
        standard = shell.read_text(encoding='utf-8').split('<style>', 1)[1].split('</style>', 1)[0]
        styles = html.split('<style>', 1)[1].split('</style>', 1)[0]
        self.assertTrue(styles.strip().startswith(standard.strip()))
        self.assertEqual(html.count('id="timeline"'), 1)
        self.assertNotIn('src="./timeline.js"', html)
        pack = json.loads(html.split('window.viSayPreview=', 1)[1].split('</script>', 1)[0])
        doc = pack['props']
        self.assertTrue(doc['live']['reader'])
        self.assertTrue(doc['shots'][doc['introIndex']]['relief'])
        self.assertTrue(all('shot' in card and 'video' not in card for card in doc['credits']['cards']))
        self.assertTrue(all('file' not in s for s in doc['shots']))
        self.assertEqual(len(doc['captions']), 10)
        files = pack['store']['files']
        self.assertTrue({'street.glb', 'audio', 'reader'} <= files.keys())
        parts = re.findall(r'id="part-\d+">([a-zA-Z0-9+/=]+)</script>', html)
        self.assertEqual(len(parts), len(pack['store']['blocks']))
        for name, original in [('street.glb', self.root / scene), ('reader', guide)]:
            index = files[name]['block']
            data = base64.b64decode(parts[index], validate=True)
            if pack['store']['blocks'][index][0]:
                data = gzip.decompress(data)
            self.assertEqual(data, original.read_bytes())
        self.assertIn('default-src \'none\'', html)

    def test_preflight_checks_registered_scene_and_district_assets_without_packaging(self):
        source = episode(self.root)
        config = self.root / 'settings.json'
        write(source, dict(read(source), realtime=config.name))
        opts = dict(scene=tetrahedron(self.root / 'Town.glb', 2.4))
        meta = dict(gw=2, gh=2, grid='h.bin', texture='t.png', bounds=[100,29,104,33],
                    world_width=40, world_height=40, world_x=0, world_z=0, world_y_scale=1)
        write(self.root/'dem.json', meta)
        (self.root/'h.bin').write_bytes(bytes(8))
        (self.root/'t.png').write_bytes(b'\x89PNG\r\n\x1a\n')
        path = [[[101,30],[101,31],[102,30],[101,30]]]
        write(self.root/'outline.json', path)
        write(self.root/'names.json', [dict(name='东区', id=654321, paths=path, point=[101.2,30.1])])
        story = dict(title='街口', body='沿河看两岸。', source='地方志', url='https://example.org/')
        opts.update(terrain='dem.json', outline='outline.json', districts='names.json',
                    districtStories={'654321':story})
        with patch('city_live.build_program', side_effect=AssertionError('unwanted build')), \
                patch('city_live.Store', side_effect=AssertionError('unwanted store')):
            write(config,opts)
            stats = build_review(source, None, check_only=True)['realtime']
            self.assertEqual(stats['districts'],1)
            self.assertEqual(stats['mode'],'realtime-html')
            for change, error in [(dict(scene='gone.glb'), 'scene'), (dict(districtStories={'1':story}), '地图区域'),
                                  (dict(chapters=[[2,'后'], [0,'前']]), '章节时间'),
                                  (dict(lights='h.bin'), '夜景点位'), (dict(outline=''), '市域底图')]:
                write(config, dict(opts, **change))
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, error):
                    build_review(source, None, check_only=True)

    def test_legacy_mode_needs_explicit_output(self):
        for kwargs in ({}, dict(check_only=True), dict(tour_preview=self.root/'sample'),
                       dict(cycles_proof=self.root/'proof')):
            with self.assertRaisesRegex(ValueError, 'bake-video'):
                build_review(self.root/'unused', None, bake_video=True, **kwargs)

    def test_procedural_street_only_exports_the_geometry(self):
        file = self.root / 'block.glb'
        tetrahedron(file, 1)

        def export(args, **kwargs):
            task = read(Path(args[2]))
            self.assertTrue(task['doc']['roam']['tourPreview'])
            self.assertTrue(task['geometryOnly'])
            folder = Path(args[3])
            folder.mkdir(parents=True)
            (folder / 'street.glb').write_bytes(file.read_bytes())

        with patch('city_live.subprocess.run', side_effect=export):
            result = generated_street(dict(roam={}), {}, [], self.root)
        self.assertEqual(result.read_bytes(), file.read_bytes())

    def test_sound_track_only_adds_silence_at_the_end(self):
        path = self.root/'mix.wav'
        tone(path, secs=1)
        with wave.open(str(path), 'rb') as f:
            before = f.readframes(f.getnframes())
        with wave.open(io.BytesIO(audio_track(path, 1.75)), 'rb') as f:
            self.assertEqual(f.getnframes(), 14000)
            self.assertEqual(f.readframes(8000), before)
            self.assertEqual(f.readframes(6000), bytes(12000))
        with self.assertRaisesRegex(ValueError, '时长'):
            audio_track(path, .6)

    def test_no_accidental_html_network_or_embedded_player(self):
        path = self.root/'note.html'
        for fragment in ('<script>x()</script>', '<img src="folder/view.jpg">', '<video></video>',
                         '<style>@import "https://example.org/a";</style>', '<a href="javascript:x()">x</a>',
                         '<article onclick="x()">', '<style>img{background:url(a)}</style>'):
            with self.subTest(fragment=fragment), self.assertRaises(ValueError):
                path.write_text(fragment)
                guide_fragment(path)
        text = '</script><img onerror="call()">\u2028'
        self.assertEqual(json.loads(json_script(text)), text)
        self.assertNotIn('<', json_script(text))

    def test_full_tour_chapters_follow_actual_runtime(self):
        for seconds in (247.5, 1294.25):
            with self.subTest(seconds=seconds):
                source = dict(scope='full', duration=seconds, fps=24, roam={},
                              shots=[dict(relief=True), dict(roam=True)])
                chapters = [[0, '开场'], [seconds - 8, '回到街口']]
                doc = timeline(source, dict(chapters=chapters))
                self.assertEqual(doc['duration'], seconds)
                self.assertEqual(doc['live']['chapters'], chapters)
                with self.assertRaisesRegex(ValueError, '章节时间'):
                    timeline(source, dict(chapters=[[seconds, '越界']]))

    def test_timeline_uses_real_geometry_for_registered_closeups(self):
        pose = [1,2,3,0,.1,10]
        shots = [dict(roam=True, poses=[pose, pose], kind='video', file='roam-0.mp4'),
                 dict(roam=True, poses=[pose, pose], kind='video', model='building.glb')]
        orig = dict(roam={}, shots=shots, duration=4, fps=24, routeStops=[{}])
        live = timeline(orig, dict(onsite={'1':0}, arrivals=[pose]))
        self.assertEqual(live['live']['onsite'], {'1':0})
        self.assertNotIn('file', live['shots'][0])
        self.assertIn('file', orig['shots'][0])
        story = dict(title='a', body='b', source='c', url='https://example.org', frame=3)
        self.assertEqual(timeline(orig, dict(districtStories={'3':dict(story,endFrame=96)}))
                         ['live']['districtStories']['3']['frame'], 3)
        for end in (3, 97, '4'):
            with self.assertRaisesRegex(ValueError, '结束帧'):
                timeline(orig, dict(districtStories={'3':dict(story,endFrame=end)}))
        for options in [dict(onsite={'1':1}), dict(arrivals=[pose,pose]), dict(details=[42]),
                        dict(vistas=[dict(label='here',pose=pose[:5]+[0])]), dict(chapters=[[4,'end']]),
                        dict(districtStories={'3':dict(url='javascript:x()',title='a',body='b',source='c')})]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                timeline(orig, options)
        with self.assertRaisesRegex(ValueError, '配准'):
            timeline(orig, dict(onsite={'0':0}))
        with self.assertRaisesRegex(ValueError, '片尾'):
            timeline(dict(orig, credits=dict(cards=[dict(shot=9)])), {})
        with self.assertRaisesRegex(ValueError, '三维地形'):
            timeline(dict(orig, shots=[dict(kind='video',file='external')]), {})

    def test_motion_input_is_finite_indexed_and_monotone(self):
        path=self.root/'traffic.json'
        actor=dict(id=1,path=0,origin=[0,1,2],yaw=0,offset=1)
        knots=[[0,0,0,0,0,0,0],[1,0,0,0,0,0,0]]
        data=dict(maxId=1,actors=[actor],paths=[dict(duration=1,knots=knots)])
        write(path, data)
        self.assertEqual(read_traffic(path), data)
        for bad in [dict(data,maxId=4),dict(data,actors=[dict(actor,path=3)]),
                    dict(data,paths=[dict(duration=1,knots=[knots[0],*knots])])]:
            write(path,bad)
            with self.assertRaises(ValueError):
                read_traffic(path)

    def test_identical_buffers_are_stored_once_without_losing_padding(self):
        paths = {}
        body = struct.pack('<9f', 0, 0, 0, 1, 0, 0, 0, 1, 0) * 512
        for n in [1,2]:
            doc=dict(asset=dict(version='2.0', generator='t'+str(n)),buffers=[dict(byteLength=len(body)+12)],
                     bufferViews=[dict(buffer=0,byteOffset=4,byteLength=len(body))])
            doc.update(scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
                       meshes=[dict(primitives=[dict(attributes=dict(POSITION=0))])],
                       accessors=[dict(bufferView=0, componentType=5126, count=len(body)//12,
                                       type='VEC3', min=[0,0,0], max=[1,1,0])])
            root=json.dumps(doc).encode()
            root+=b' '*(-len(root)%4)
            payload=struct.pack('<I',n)+body+bytes(8)
            p=self.root/f'{n}.glb'
            p.write_bytes(struct.pack('<4sIII4s',b'glTF',2,28+len(root)+len(payload),len(root),b'JSON')+
                          root+struct.pack('<I4s',len(payload),b'BIN\0')+payload)
            paths[p.name]=p
        store=Store(self.root/'chunks')
        store.models(paths)
        self.assertEqual(len(store.blocks),3)
        self.assertEqual(store.saved,len(body))

        def block(i):
            filename,compressed,size=store.blocks[i]
            data=base64.b64decode(filename.read_bytes())
            decoded=gzip.decompress(data) if compressed else data
            self.assertEqual(size,len(decoded))
            return decoded

        for name,path in paths.items():
            row=store.index[name]
            rest=block(row['block'])
            [(offset,id_)]=row['join']
            self.assertEqual(rest[:offset]+block(id_)+rest[offset:],path.read_bytes())


if __name__ == '__main__':
    unittest.main()
