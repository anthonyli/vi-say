# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from city_starlight import SCALE, _layout, prepare_starlight


class CityStarlight(unittest.TestCase):
    def test_shared_short_label_keeps_both_route_markers(self):
        config = dict(places=[], districts=dict(features=[]))
        east = dict(label='东岸公园', shortLabel='公园', lon=112.2, lat=30.2)
        west = dict(label='西岸公园', shortLabel='公园', lon=112.8, lat=30.7)
        _, _, places, _, route = _layout(config, [east, west, east])
        self.assertEqual([p['name'] for p in places], ['东岸公园', '西岸公园'])
        self.assertEqual([p['point'] for p in places], route[:2])
        self.assertEqual(route[0], route[2])
        with self.assertRaisesRegex(ValueError, '重名'):
            _layout(config, [east, dict(west, label='东岸公园')])

    def test_municipal_lights_and_ground_labels(self):
        def ring(x, y, size):
            return [[x,y],[x+size,y],[x+size,y+size],[x,y+size],[x,y]]

        polygons = [[ring(112,30,1), ring(112.2,30.2,.6)], [ring(113.5,30.4,.2)]]
        feature = dict(properties=dict(name='岛区', centroid=[112.5,30.5]),
                       geometry=dict(type='MultiPolygon',coordinates=polygons))
        places = [dict(name=f'地名{i}',coords=[112.1+.001*i,30.1]) for i in range(12)]
        config = dict(places=places, districts=dict(features=[feature]))
        stops = [dict(label='地名1',lon=112.101,lat=30.1),dict(label='岛上',lon=113.6,lat=30.5)]
        mask, _, _, _, _ = _layout(config, stops)
        with tempfile.TemporaryDirectory() as temp:
            layout, media = prepare_starlight(config, stops, Path(temp))
            self.assertEqual(len(media),2)
            self.assertEqual(len(layout['route']), 2)
            self.assertEqual(len(layout['places']), 13)
            self.assertEqual(layout['districts'][0]['name'], '岛区')
            for x,y in layout['targets']+[layout['districts'][0]['point']]:
                self.assertTrue(mask.getpixel((round(x*SCALE),round(y*SCALE))))
            boxes = []
            for item in layout['places']+layout['districts']:
                x, y = item['label']
                self.assertLess(y,580)
                half = len(item['name'])*11.5
                for u,v,r in boxes:
                    self.assertTrue(abs(u-x)>=half+r or abs(v-y)>=34)
                boxes.append((x,y,half))
            with Image.open(Path(temp)/layout['lights']) as image:
                r,g,b = np.asarray(image).mean(axis=(0,1))
                self.assertTrue(b>g>r)
            original = [Path(src).read_bytes() for src,_ in media]
            again, files = prepare_starlight(config, stops, Path(temp))
            self.assertEqual(again,layout)
            self.assertEqual(original,[Path(src).read_bytes() for src,_ in files])

    def test_terrain_palette(self):
        colors = json.loads((ROOT/'assets/city-story/local-map-style.json').read_text())
        for key in ('ground','water','relief','route','area','artery','label'):
            r,g,b = bytes.fromhex(colors[key][1:])
            self.assertTrue(b>g>r, key)
