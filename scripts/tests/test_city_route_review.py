# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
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

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from city_production import build_review
from city_poster import prepare


class CityRouteReview(unittest.TestCase):
    def test_offline_versions_and_model(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            def write(name,obj):
                (root/name).write_text(json.dumps(obj,ensure_ascii=False))
                return name
            with wave.open(str(root/'a.wav'),'wb') as stream:
                stream.setparams((1,2,8000,0,'NONE',''))
                stream.writeframes(bytes(80000))
            for color in ['red','green','blue']:
                Image.new('RGB',(256,128),color).save(root/(color+'.png'))
            def coord(x,z):
                return [(x/256+8)/16*360-180,math.degrees(math.atan(math.sinh(math.pi*(1-2*(z/256+8)/16))))]
            ring=[coord(x,z) for x,z in [(0,0),(100,0),(100,100),(0,100),(0,0)]]
            area=write('area.json',dict(type='FeatureCollection',features=[dict(properties=dict(adcode=1,name='本城'),geometry=dict(type='Polygon',coordinates=[ring]))]))
            mp=write('map.json',dict(current=dict(id='1',name='本城',coords=coord(60,60)),provinceId=1,country=area,districts=area,footprints=write('hist.json',[])))
            stops=[dict(start=t,label=label,lon=coord(x,x)[0],lat=coord(x,x)[1],flightSeconds=.25,range=70) for x,t,label in [(20,1,'古桥'),(60,3,'钟楼')]]
            spec=dict(stops=stops,texture='green.png',attribution='测试用人工几何',annotations=write('labels.json',dict(roads=[dict(name='河街',path=[[0,20],[90,20]])],landmarks=[dict(name='老钟楼',xz=[60,60])])),terrain=write('terrain.json',dict(w=100,h=100,x=8,y=8,size=256,zoom=4,gw=2,gh=2,dem=[0,1,2,3],buildings=[[12,[[50,50],[50,70],[70,70],[70,50]]]])))
            spec['network'] = write('roads.json', dict(
                roads=[dict(cls='primary', path=[[20,20],[60,20],[60,60]])],
                water=[[[0,80],[10,90],[4,97]]]))
            spec['routeSpeed'] = 2
            plan=dict(scope='excerpt',title='三维测试',fps=24,map=mp,audio='a.wav',captions=write('caps.json',dict(captions=[dict(start=.1,end=4.8,text='走过钟楼。',en='Visit the tower.',keywordsEn=['tower'])])),route3d=write('route.json',spec),shots=[dict(start=0,map='intro'),dict(start=1,image='red.png'),dict(start=2,image='blue.png',transition='dissolve'),dict(start=3,image='green.png')])
            plan['shots'][2]['photo_transition'] = 'city-arch'
            planfile=root/write('plan.json',plan)
            out=root/'previews'
            stops[-1]['mapOnly'] = True
            write('route.json', spec)
            with self.assertRaisesRegex(ValueError, '纯地图站'):
                build_review(planfile, out)
            plan['shots'][-1] = dict(start=3, map='local')
            write('plan.json', plan)
            plan['forbidden_mentions'] = ['老钟楼']
            write('plan.json', plan)
            with self.assertRaisesRegex(ValueError, '老钟楼'):
                build_review(planfile, out)
            del plan['forbidden_mentions']
            plan['shots'][1]['label']='口播提示：先说地名'
            write('plan.json', plan)
            with self.assertRaisesRegex(ValueError, '制作提示'):
                build_review(planfile,out)
            del plan['shots'][1]['label']
            write('plan.json', plan)
            stable = build_review(planfile, root/'stable').parent
            props = json.loads((stable/'timeline.js').read_text().split(' = ',1)[1].strip().rstrip(';'))['props']
            self.assertEqual(props['captions'][0]['text'], '走过钟楼')
            self.assertEqual(props['captions'][0]['en'], 'Visit the tower.')
            self.assertEqual(props['captions'][0]['keywords'], ['钟楼'])
            self.assertEqual(props['captions'][0]['keywordsEn'], ['tower'])
            self.assertIn('Visit the tower.\n', (stable/'英文字幕.srt').read_text())
            self.assertTrue((stable/'media/route-basemap.jpg').is_file())
            self.assertGreater(len(props['routeStops'][1]['stableRoute']['path']), 2)
            for station in props['routeStops']:
                self.assertNotIn('cityPanorama', station)
                self.assertNotIn('overview', station)
            self.assertFalse((stable/'media/hop-1.mp4').exists())
            # A 3D stop may lead into a flat map, including one inherited by a revision.
            lon, lat = coord(40, 20)
            street = dict(image='green.png', zoom=4, x=8, y=8, tile=512, scale=12,
                          labels=[dict(label='沿途旧称', lon=lon, lat=lat)])
            mixed = dict(spec, stops=[dict(stops[0], streetScene=True), dict(stops[1], shortLabel='旧钟', labelEn='Bell Tower')],
                         streetMap=street)
            write('route.json', mixed)
            for term in ('旧钟', '沿途旧称', 'Bell Tower'):
                write('plan.json', dict(plan, forbidden_mentions=[term]))
                with self.assertRaisesRegex(ValueError, term):
                    build_review(planfile, root/'mixed')
            write('plan.json', plan)
            # Both stations fit, but the detour crosses the southern edge.
            mixed['road_legs'] = write('legs.json', {'1': [[20,20],[20,95],[60,95],[60,60]]})
            write('route.json', mixed)
            with self.assertRaisesRegex(ValueError, '街区底图未覆盖路线'):
                build_review(planfile, root/'mixed')
            street['locationsOnly'] = True
            write('route.json', mixed)
            preview = build_review(planfile, root/'mixed')
            self.assertTrue((preview.parent/'media/hop-0.mp4').is_file())
            self.assertFalse((preview.parent/'media/hop-1.mp4').exists())
            subprocess.run(['node', str(ROOT/'scripts/tests/check_offline_city.mjs'), str(preview), '--street'], check=True)
            write('route.json', spec)
            write('plan.json', dict(plan, forbidden_mentions=['沿途旧称']))
            with self.assertRaisesRegex(ValueError, '沿途旧称'):
                build_review(planfile, root/'mixed')
            write('plan.json', plan)
            spec['routeCamera'] = 'cinematic'
            write('route.json', spec)
            first=build_review(planfile,out).parent
            self.assertEqual(first.name,'v1')
            timeline=json.loads((first/'timeline.js').read_text().split(' = ',1)[1].strip().rstrip(';'))
            props=timeline['props']
            self.assertEqual(props['shots'][2]['photoTransition'], 'city-arch')
            self.assertTrue(props['shots'][0]['particleColors'])
            self.assertEqual(props['shots'][0]['particleFile'], props['shots'][1]['file'])
            route=props['routeStops'][1]
            self.assertEqual(route['flightSeconds'], .125)
            self.assertEqual(props['routeStops'][0]['flightSeconds'], .25)
            self.assertEqual(route['start'], 3)
            self.assertGreater(len(route['overview']['points']),2)
            self.assertTrue((first/'media'/route['overview']['file']).is_file())
            # Even a saturated green input tile must use the same cool cartography in both city views.
            for filename in ('from-0.jpg',route['overview']['file']):
                with Image.open(first/'media'/filename) as scene:
                    red, green, blue = scene.convert('RGB').resize((1,1), Image.Resampling.BOX).getpixel((0,0))
                    self.assertGreater(blue,red+12)
                    self.assertGreater(green,red+12)
            model=(first/'城市模型.glb').read_bytes()
            self.assertEqual(model[:4],b'glTF')
            length=struct.unpack_from('<I',model,12)[0]
            gltf=json.loads(model[20:20+length]);self.assertTrue(any(n.get('name')=='古桥' for n in gltf['nodes']))
            self.assertTrue({'Roads','Buildings and vegetation'} <= {n.get('name') for n in gltf['nodes'] if 'mesh' in n})
            self.assertIn('城市全景.html',(first/'index.html').read_text())
            self.assertTrue((first/'media/hop-1.mp4').is_file())
            archive=out/'分享包/本城-v1-离线播放.zip'
            subprocess.run([sys.executable,str(ROOT/'scripts/production.py'),'city-share',str(first),'--output',str(archive)],check=True)
            copied=root/'offline/v1'
            with zipfile.ZipFile(archive) as bundle:
                self.assertNotIn('共享资源', ''.join(bundle.namelist()))
                bundle.extractall(copied)
            self.assertEqual((copied/'media/narration.wav').read_bytes(),(first/'media/narration.wav').read_bytes())
            hidden=root/'original-away'
            out.rename(hidden)
            try:
                subprocess.run(['node',str(ROOT/'scripts/tests/check_offline_city.mjs'),str(copied/'index.html')],check=True)
                subprocess.run([sys.executable,str(ROOT/'scripts/production.py'),'city-render',str(copied),'--output-dir',str(root/'delivery')],check=True)
            finally:
                hidden.rename(out)
            self.assertEqual([p.name for p in (root/'delivery/v1').iterdir()],['城市正片-v1.mp4'])
            # A missing frozen preview component must fail before starting another render.
            player=first/'player.js'
            player.rename(first/'missing-player')
            damaged=subprocess.run([sys.executable,str(ROOT/'scripts/production.py'),'city-render',str(first),'--output-dir',str(root/'other')],capture_output=True,text=True)
            self.assertNotEqual(damaged.returncode,0)
            self.assertIn('player.js',damaged.stderr)
            self.assertFalse((root/'other').exists())
            (first/'missing-player').rename(player)
            target=first/'media/narration.wav'
            before=target.stat().st_ino
            # A flat revision exercises the ordinary picture-to-picture branch and the same pool.
            plan['shots'][-1] = dict(start=3, image='green.png')
            del plan['route3d']
            plan['title']='第二稿'
            write('plan.json',plan)
            second=build_review(planfile,out).parent
            self.assertEqual(second.name,'v2');self.assertEqual((second/'media/narration.wav').stat().st_ino,before)
            self.assertNotEqual((first/'timeline.js').read_bytes(),(second/'timeline.js').read_bytes())
            self.assertEqual((out/'latest').resolve(),second)
            movie=root/'transition.mp4'
            # A media variant lives outside the version directory in the shared pool.
            # Exercise an actual shared image on the render server as well as file://.
            second_props=json.loads((second/'timeline.js').read_text().split(' = ',1)[1].strip().rstrip(';'))['props']
            photo=second/'media'/second_props['shots'][2]['file']
            external=root/'source-variants/blue.png'
            external.parent.mkdir()
            external.write_bytes(photo.read_bytes())
            photo.unlink()
            photo.symlink_to(external)
            subprocess.run(['node',str(ROOT/'assets/remotion/render-preview.mjs'),str(second),str(movie),'--composition-entry',str(ROOT/'assets/city-story/review.jsx'),'--frames','48-58','--scale','.5'],check=True)
            self.assertGreater(movie.stat().st_size,1000)
            plan['shots'][2]['transition']='cut';write('plan.json',plan)
            with self.assertRaisesRegex(ValueError,'硬切'):build_review(planfile,out)
            self.assertFalse((out/'v3').exists())
            plan['shots'][2]['transition']='dissolve'
            plan['shots'][-1]=dict(start=3,map='local')
            plan.update(route3d='route.json', intro_video=str(root/'delivery/v1/城市正片-v1.mp4'), intro_video_end=1.5)
            write('plan.json',plan)
            plan['shots'][2].pop('photo_transition')
            plan['shots'][2].pop('transition')
            write('plan.json',plan)
            approved=dict(stop=str(first/'media/stop-1.jpg'),hop=str(first/'media/hop-1.mp4'),
                          **{'from':str(first/'media/from-1.jpg')})
            stops[1]['approved_view']=approved
            write('route.json',spec)
            third=build_review(planfile,out).parent
            for key,file in approved.items():
                self.assertEqual((third/'media'/Path(file).name).read_bytes(), Path(file).read_bytes())
            third_props=json.loads((third/'timeline.js').read_text().split(' = ',1)[1].strip().rstrip(';'))['props']
            self.assertEqual(third_props['shots'][2]['photoTransition'],'city-wave')
            opening=third_props['shots'][0]
            self.assertEqual(opening['introEnd'],1.5)
            self.assertNotIn('particleColors',opening)
            self.assertNotIn('starlight',opening)
            self.assertEqual((third/'media'/opening['introFile']).read_bytes(),Path(plan['intro_video']).read_bytes())
            brief=dict(city='本城',style={key:'blue.png' for key in ('16x9','4x3','3x4')},place=dict(name='古桥',visual='三孔桥拱',source='地方志',image='green.png'),detail=dict(name='茶碗',visual='碗口纹路',source='馆藏'))
            for key in brief['style']:
                rec=prepare(root,root/write('brief.json',brief),key)
                self.assertEqual(Path(rec['path']).read_text(),rec['prompt'])
                self.assertEqual(len(rec['referenced_image_paths']),2)
