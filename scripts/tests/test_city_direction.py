# SPDX-License-Identifier: Apache-2.0
"""From portable metres and WGS84 to local shots and measured timeline anchors."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_direction import aerial, anchors, block, framing, ground, make_models, place
from city_model import build, example
from city_roam import read_glb


def tile(zoom=15):
    # Longitude and latitude zero project to the centre of the Web Mercator world.
    half = 2 ** (zoom - 1)
    return dict(x=half-1, y=half-1, size=128, zoom=zoom, w=256, h=256, metresPerUnit=5,
                baseElevation=10, verticalScale=.2, gw=2, gh=2, dem=[10, 20, 30, 40])


class CityDirection(unittest.TestCase):
    def setUp(self):
        f = tempfile.TemporaryDirectory()
        self.addCleanup(f.cleanup)
        self.base = Path(f.name).resolve()

    def make(self, entries, name='take'):
        dest = self.base / name
        (dest/'models').mkdir(parents=True)
        route = dict(street_models=[])
        shots = make_models(entries, self.base, dest, tile(), route)
        return shots, route, dest

    def test_two_distances_use_one_site_and_consistent_camera(self):
        entries = dict(tower=dict(label='石塔', source='测试立面和量测', coords=[0, 0],
                                  scale_note='以塔顶实高校核', kind='stone_pagoda', yaw=.4,
                                  dimensions=dict(height=18, diameter=8, sides=6, storeys=3)))
        original = deepcopy(entries)
        shots, route, dest = self.make(entries)
        self.assertEqual(entries, original)
        shot = shots['tower']
        site, = route['street_models']
        self.assertEqual(shot['landmark'], site['label'])
        self.assertTrue(shot['outdoor'])
        self.assertEqual(site['scale'], .2)
        self.assertEqual(site['yaw'], .4)
        self.assertEqual(site['xz'], [128, 128])
        self.assertEqual(site['rights'], 'original')
        self.assertEqual(site['credit'], shot['credit'])
        self.assertEqual(shot['scale_note'], entries['tower']['scale_note'])
        low, high = dest/site['model'], dest/shot['model']
        self.assertNotEqual(low, high)
        self.assertLess(low.stat().st_size, high.stat().st_size)
        for model in (low, high):
            doc = read_glb(model)
            points = [doc['accessors'][m['primitives'][0]['attributes']['POSITION']]
                      for m in doc['meshes']]
            self.assertAlmostEqual(max(p['max'][1] for p in points), 18)
            self.assertAlmostEqual(min(p['min'][1] for p in points), 0)
        poses, radius = framing(high, 'stone_pagoda')
        self.assertEqual(shot['poses'], poses)
        self.assertEqual(site['clearance_m'], radius)
        self.assertGreaterEqual(radius, 4)
        self.assertGreater(poses[0][4], poses[1][4])
        self.assertAlmostEqual(poses[0][0], 0, places=5)
        self.assertTrue(all(0 < p[1] < 9 and p[5] > 18 for p in poses))
        self.assertEqual(json.loads(high.with_suffix('.json').read_text())['dimensions']['height'], 18)

    def test_object_specific_poses_and_overrides_survive_a_second_build(self):
        poses = [[0, .15, 0, -.23, .91, .64], [0, .10, 0, .56, .39, .51]]
        entries = dict(
            flat=dict(label='书', source='书面', kind='printed_panel'),
            sign=dict(label='牌', source='牌面', kind='printed_panel', dimensions=dict(upright=True)),
            bowl=dict(label='茶碗', source='口沿', kind='porcelain_bowl', poses=poses))
        shots, route, dest = self.make(entries)
        self.assertFalse(route['street_models'])
        self.assertNotIn('landmark', shots['bowl'])
        self.assertFalse(list((dest/'models').glob('*.street.glb')))
        self.assertGreater(shots['flat']['poses'][0][4], 1.2)
        self.assertLess(shots['sign']['poses'][0][4], .4)
        self.assertEqual(shots['bowl']['poses'], poses)
        default, radius = framing(dest/shots['bowl']['model'], 'porcelain_bowl')
        self.assertGreater(default[0][4], .7)
        self.assertLess(default[1][4], .5)
        self.assertAlmostEqual(radius, math.sqrt(2)*.1)
        other, again, dest2 = self.make(entries, 'second')
        self.assertEqual((shots, route), (other, again))
        for f in (dest/'models').iterdir():
            self.assertEqual(f.read_bytes(), (dest2/'models'/f.name).read_bytes())

    def test_signed_external_asset_keeps_poses_and_provenance(self):
        path = self.base/'existing.glb'
        build(example('hip_hall'), path)
        poses = [[0, 4, 0, 0, .4, 18], [0, 4, 0, .5, .2, 16]]
        entry = dict(label='展厅', glb=path.name, poses=poses, source='实测图', rights='original')
        shots, _, dest = self.make(dict(hall=entry))
        self.assertEqual((dest/shots['hall']['model']).read_bytes(), path.read_bytes())
        self.assertEqual(shots['hall']['poses'], poses)
        self.assertEqual(shots['hall']['evidence'], entry['source'])

    def test_projection_zoom_elevation_and_invalid_locations(self):
        for zoom in (14, 16, 17):
            t = tile(zoom)
            self.assertEqual(place(t, [0, 0]), [128, 128])
            east = [180/2**zoom, 0]
            self.assertEqual(place(t, east), [192, 128])
            self.assertLess(place(t, [0, .0001])[1], 128)
            self.assertAlmostEqual(ground(t, place(t, east)), 3.5)
            for bad in (None, [0], [0, 0, 1], [True, 0], [0, math.nan], [4, 30], [181, 0], [0, 90]):
                with self.subTest(point=bad), self.assertRaises(ValueError):
                    place(t, bad)
        base = dict(label='匾额', kind='printed_panel', source='测试图', coords=[0, 0], scale_note='实测')
        bad = [('local', base), ('../model', base), ('x', dict(base, coords=[4, 30])),
               ('x', dict(base, scale_note='')), ('x', dict(base, source='  '))]
        for i, (key, spec) in enumerate(bad):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.make({key: spec}, str(i))

    def test_approach_fits_a_tour_near_a_corner_and_generates_panorama_choices(self):
        t = tile()
        for x in (15,128,245):
            for z in (15,128,245):
                start, end = aerial(t, [[x,z],[x+4,z+1]])
                self.assertLess(end[5],start[5])
                for a,b,c,yaw,pitch,r in (start,end):
                    # Check each camera corner at its intersection with a horizontal plane.
                    for v in (-.3346,.3346):
                        h = math.sin(pitch) - v*math.cos(pitch)
                        for u in (-.595,.595):
                            dx = (math.sin(pitch)*u*math.cos(yaw)-v*math.sin(yaw))*r/h
                            dz = (-math.sin(pitch)*u*math.sin(yaw)-v*math.cos(yaw))*r/h
                            self.assertTrue(0 < a+dx < t['w'] and 0 < c+dz < t['h'])
        plan = dict(realtime={})
        route = dict(stops=[dict(lon=0,lat=0)],street_models=[])
        story = dict(lines=[dict(id=k,scene=k) for k in ('intro','overview','local')])
        block(story, {}, plan, route, t)
        self.assertEqual(plan['realtime']['vistas'][0]['pose'], plan['shots'][1]['poses'][0])
        self.assertTrue(plan['realtime']['vistas'][-1]['dusk'])

    def test_route_match_cut_and_retiming_are_repeatable(self):
        poses = [[0, 4, 0, 0, .4, 18], [0, 4, 0, .5, .2, 16]]
        models = {s: dict(label=s, poses=poses) for s in ('bell', 'tea', 'book')}
        models['tower'] = dict(label='塔', poses=poses, landmark='塔', outdoor=True)
        route = dict(street_models=[dict(label='塔', xz=[128, 128], scale=.2)])
        story = dict(lines=[
            dict(id='open', scene='intro', chapter='开场'),
            *[dict(id=s, scene=s, match=True) for s in ('bell', 'tea', 'book')],
            dict(id='wide', scene='overview'), dict(id='entry', scene='local'),
            dict(id='arrive', scene='tower', approach='onsite', chapter='塔',
                 area=dict(id=12, label='城区', through='detail')),
            dict(id='detail'),
        ])
        original = deepcopy(story)
        plan = dict(realtime={})
        chapters, districts = block(story, models, plan, route, tile())
        self.assertEqual(story, original)
        self.assertEqual(len(plan['shots']), 4)
        self.assertEqual([s['cue'] for s in plan['match_cut']], ['bell','tea','book'])
        self.assertEqual(plan['shots'][1]['role'], 'overview')
        self.assertEqual(plan['shots'][2]['join_next'], dict(label='塔'))
        self.assertEqual(plan['shots'][2]['poses'][0][:3], [128, 3, 128])
        self.assertEqual(plan['realtime']['onsite'], {'6':5})
        original_anchors = deepcopy(districts)
        rows = [dict(id='open', start=.1), dict(id='arrive', start=5.001), dict(id='detail', end=7.25)]
        live = plan['realtime']
        anchors(live, chapters, districts, rows, 24)
        self.assertEqual(live['chapters'], [[0, '开场'], [5.001, '塔']])
        self.assertEqual(live['districtStories']['12'], dict(label='城区', frame=121, endFrame=174))
        self.assertEqual(districts, original_anchors)
        rows[1]['start'], rows[2]['end'] = 6, 8.01
        anchors(live, chapters, districts, rows, 30)
        self.assertEqual(live['districtStories']['12'], dict(label='城区', frame=180, endFrame=241))
        self.assertEqual(districts, original_anchors)

    def test_custom_street_composition_keeps_its_camera_and_late_chapter(self):
        frames = [[25,2,35,.2,.3,12],[26,3,39,.3,.25,11]]
        shot = dict(id='both', scene='vista', chapter='河岸')
        story = dict(lines=[dict(id=k,scene=k) for k in ('intro','local')]+[shot])
        plan = dict(realtime={})
        with self.assertRaisesRegex(ValueError,'vista'):
            block(story, {}, plan, dict(street_models=[]), tile())
        shot.update(label='隔河相望', poses=frames)
        chapters, areas = block(story, {}, plan, dict(street_models=[]), tile())
        self.assertEqual(plan['shots'][-1],dict(cue='both',label='隔河相望',map='local',role='vista',poses=frames))
        anchors(plan['realtime'],chapters,areas,[dict(id='intro',start=.2),dict(id='both',start=8.2)],24)
        self.assertEqual(plan['realtime']['chapters'],[[8.2,'河岸']])

    def test_invalid_scene_joins_and_duplicate_district(self):
        intro = dict(id='intro', scene='intro')
        local = dict(id='local', scene='local', area=dict(id=8))
        tower = dict(id='tower', scene='tower', approach='onsite')
        for lines in ([local], [intro, tower], [intro, local, tower],
                      [intro, local, dict(id='end', area=dict(id='8'))],
                      [intro, dict(id='unknown', scene='missing')]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                block(dict(lines=lines), {'tower': dict(label='塔')},
                      dict(realtime={}), dict(street_models=[]), tile())
