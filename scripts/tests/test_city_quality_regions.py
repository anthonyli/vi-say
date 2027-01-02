# SPDX-License-Identifier: Apache-2.0
"""Offline checks for district selection and narration in complete city tours."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_direction import anchors
from city_quality_regions import inspect_regions


def edition(n=2):
    features, buttons, captions, stories = [], [], [], {}
    for i in range(n):
        x, code, name = 110 + i, str(100 + i), f'新区{i}'
        ring = [[x, 31], [x+1, 31], [x, 32], [x, 31]]
        geometry = (dict(type='MultiPolygon', coordinates=[[ring]]) if i else
                    dict(type='Polygon', coordinates=[ring]))
        features.append(dict(properties=dict(name=name, adcode=int(code)), geometry=geometry))
        buttons.append(dict(id=code, name=name, point=[x+.1, 31.2], paths=[ring[:-1]]))
        captions.append(dict(id=code, text=f'{name}的一天', start=i+.01, end=i+.85))
        stories[code] = dict(title=name, body=f'{name}有{i+1}座渡口', source='地方档案馆',
                             url='https://example.org/records', cue=code, through=code)
    live = dict(districts=list(reversed(buttons)))
    anchors(live, [], stories, captions, 24)
    return dict(live=live, captions=captions, fps=24, duration=n,
                map=dict(districts=dict(type='FeatureCollection', features=features)))


class DistrictQuality(unittest.TestCase):
    def test_real_cue_math_button_order_and_shared_source(self):
        for count in (1, 2, 5):
            with self.subTest(count=count):
                doc = edition(count)
                original = deepcopy(doc)
                report = inspect_regions(doc)
                self.assertEqual(report['errors'], [])
                self.assertEqual(report['metrics'], dict(districts=count, district_stories=count,
                                                         district_jumps=count))
                self.assertEqual([q['id'] for q in report['checks']],
                                 [d['id'] for d in doc['live']['districts']])
                last = report['checks'][-1]
                self.assertEqual((last['frame'], last['endFrame'], last['firstLine']), (1, 21, '新区0的一天'))
                self.assertEqual(doc, original)

    def test_no_silent_omissions_or_mismatched_boundaries(self):
        doc = edition()
        del doc['live']['districtStories']['100']
        self.assertIn('新区0', ''.join(inspect_regions(doc)['errors']))
        doc['live']['districts'].pop()
        self.assertIn('100', ''.join(inspect_regions(doc)['errors']))
        for change in (dict(id='101'), dict(id=None), dict(name=' '), dict(point=[0]),
                       dict(paths=[[[1, 1], [1, 2], [1, 3]]]), dict(paths=[])):
            with self.subTest(change=change):
                doc = edition()
                doc['live']['districts'][-1].update(change)
                self.assertTrue(inspect_regions(doc)['errors'])
        doc = edition()
        a, b = doc['live']['districts']
        a['paths'], b['paths'] = b['paths'], a['paths']
        self.assertIn('不相交', ''.join(inspect_regions(doc)['errors']))

    def test_reused_and_uncredited_stories(self):
        for change in (dict(body='新区1 有１座渡口！'), dict(body=' '), dict(title='\n'),
                       dict(source=None), dict(url='https://'), dict(url='http://example.org'),
                       dict(url='https://[broken'), dict(url='https://a b')):
            with self.subTest(change=change):
                doc = edition()
                doc['live']['districtStories']['101'].update(change)
                self.assertTrue(inspect_regions(doc)['errors'])

    def test_distinct_and_complete_listening_intervals(self):
        doc = edition()
        stories = doc['live']['districtStories']
        stories['100']['endFrame'] = stories['101']['frame']
        self.assertEqual(inspect_regions(doc)['errors'], [])
        for change in (dict(frame=True), dict(frame=-1), dict(frame=2), dict(frame=25),
                       dict(endFrame=None), dict(endFrame=1), dict(endFrame=20),
                       dict(endFrame=48), dict(endFrame=49)):
            with self.subTest(change=change):
                bad = deepcopy(doc)
                bad['live']['districtStories']['100'].update(change)
                self.assertTrue(inspect_regions(bad)['errors'])
        stories['101']['frame'] = stories['100']['frame']
        self.assertIn('重叠', ''.join(inspect_regions(doc)['errors']))

    def test_map_shot_priority_cannot_select_another_district(self):
        doc = edition()
        doc['shots'] = [dict(first=1, last=25, region=True, district=1)]
        self.assertFalse(inspect_regions(doc)['errors'])
        doc['shots'][0]['district'] = 0
        self.assertIn('另一个区县', ''.join(inspect_regions(doc)['errors']))

    def test_malformed_or_empty_metadata_returns_findings(self):
        for change in (dict(live=None), dict(map=None), dict(captions=None), dict(duration=0),
                       dict(fps=float('nan')), dict(live=dict(districts=[None]))):
            with self.subTest(change=change):
                self.assertTrue(inspect_regions(dict(edition(), **change))['errors'])
