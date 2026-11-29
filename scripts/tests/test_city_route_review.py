# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import json
import math
import struct
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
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
            plan=dict(scope='excerpt',title='三维测试',fps=24,map=mp,audio='a.wav',captions=write('caps.json',dict(captions=[dict(start=.1,end=4.8,text='走过钟楼。',en='Visit the tower.')])),route3d=write('route.json',spec),shots=[dict(start=0,map='intro'),dict(start=1,image='red.png'),dict(start=2,image='blue.png',transition='dissolve'),dict(start=3,image='green.png')])
            planfile=root/write('plan.json',plan)
            out=root/'previews'
            stops[-1]['mapOnly'] = True
            write('route.json', spec)
            with self.assertRaisesRegex(ValueError, '纯地图站'):
                build_review(planfile, out)
            plan['shots'][-1] = dict(start=3, map='local')
            write('plan.json', plan)
            first=build_review(planfile,out).parent
            self.assertEqual(first.name,'v1')
            timeline=json.loads((first/'timeline.js').read_text().split(' = ',1)[1].strip().rstrip(';'))
            self.assertEqual(timeline['props']['shots'][2]['photoTransition'],'dissolve')
            model=(first/'城市模型.glb').read_bytes()
            self.assertEqual(model[:4],b'glTF')
            length=struct.unpack_from('<I',model,12)[0]
            gltf=json.loads(model[20:20+length]);self.assertTrue(any(n.get('name')=='古桥' for n in gltf['nodes']))
            self.assertIn('城市全景.html',(first/'index.html').read_text())
            self.assertTrue((first/'media/hop-1.mp4').is_file())
            copied=Path(shutil.copytree(first,root/'offline/v1'))
            hidden=root/'original-away'
            out.rename(hidden)
            try:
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
            subprocess.run(['node',str(ROOT/'assets/remotion/render-preview.mjs'),str(second),str(movie),'--composition-entry',str(ROOT/'assets/city-story/review.jsx'),'--frames','48-58','--scale','.5'],check=True)
            self.assertGreater(movie.stat().st_size,1000)
            plan['shots'][2]['transition']='cut';write('plan.json',plan)
            with self.assertRaisesRegex(ValueError,'硬切'):build_review(planfile,out)
            self.assertFalse((out/'v3').exists())
            brief=dict(city='本城',style={key:'blue.png' for key in ('16x9','4x3','3x4')},place=dict(name='古桥',visual='三孔桥拱',source='地方志',image='green.png'),detail=dict(name='茶碗',visual='碗口纹路',source='馆藏'))
            for key in brief['style']:
                rec=prepare(root,root/write('brief.json',brief),key)
                self.assertEqual(Path(rec['path']).read_text(),rec['prompt'])
                self.assertEqual(len(rec['referenced_image_paths']),2)
