# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import copy
from pathlib import Path
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_editorial import check_opening_invitation, TOPICS, repeated_invitation, script_coverage, story_review


class CityEditorial(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.audio = Path(tmp.name)/'voice.wav'
        self.sound()
        self.caps = [dict(start=i, end=i+.8, text=t) for i, t in enumerate(
            ['下一站想看哪座城', '早年称渡口县', '后来改称江州', '你还想带孩子去哪条街'])]
        self.ids = {str(i):i for i in range(4)}
        self.shots = [dict(kind='map', start=0), dict(kind='image',start=1,credit='作者')]
        self.plan = dict(scope='topic',coverage={'城名沿革':dict(cue='1',through='2',source='地方志，沿革卷',
            detail='称渡口县',steps=[dict(cue='1',mention='渡口县',text='早年 · 渡口县'),
                                      dict(cue='2',mention='江州',text='后来 · 江州')])},
            ending=dict(cue='3',credits=['地图与摄影 · 作者']))

    def sound(self, gap=False):
        with wave.open(str(self.audio),'wb') as stream:
            stream.setparams((1,2,8000,0,'NONE',''))
            for i in range(4):
                stream.writeframes((b'\0\0' if gap and i in (2,3) else b'\0\x20')*8000)

    def review(self):
        return story_review(self.plan,self.caps,self.ids,self.shots,self.audio,4)

    def test_full_requires_each_topic_and_bound_detail(self):
        plan = dict(coverage={t:dict(cue='1',detail='渡口县',source='志书') for t in TOPICS})
        self.assertTrue({'人物与文艺','地方诗文'}.issubset(plan['coverage']))
        for topic in TOPICS:
            missing = copy.deepcopy(plan)
            del missing['coverage'][topic]
            with self.subTest(topic=topic), self.assertRaisesRegex(ValueError,topic):
                script_coverage(missing,self.caps,self.ids)
        plan['coverage']['吃'].update(detail='鱼面')
        with self.assertRaisesRegex(ValueError,'吃'):
            script_coverage(plan,self.caps,self.ids)

    def test_forbidden_english_name_across_two_captions(self):
        self.plan['forbidden_mentions'] = ['Example Name']
        self.caps[1]['en'] = 'A visit from Example'
        self.caps[2]['en'] = 'NAME in July.'
        with self.assertRaisesRegex(ValueError, 'Example Name'):
            script_coverage(self.plan, self.caps, self.ids)

    def test_map_invitation_supports_both_series_openings_and_split_captions(self):
        for city in ('城', '城市'):
            check_opening_invitation({}, [f'下一站想看哪座{city}？', '把地名留在评论里。'])
        with self.assertRaisesRegex(ValueError, '地图段'):
            check_opening_invitation({}, ['今天去常山。'])
        check_opening_invitation({'scope': 'excerpt'}, ['今天去常山。'])
        check_opening_invitation({'opening_invitation': '下期讲哪儿？留言告诉我。'},
                                 ['下期讲哪儿？留言告诉我。'])

    def test_full_review_rejects_invitation_after_map_or_running_past_cut(self):
        self.plan['scope'] = 'full'
        for topic in TOPICS:
            self.plan['coverage'].setdefault(topic, dict(cue='1', detail='渡口县', source='地方志'))
        self.caps[0]['text'] = '下一站想看哪座城？把地名留在评论里。'
        self.review()
        self.shots[1]['start'] = .5
        with self.assertRaisesRegex(ValueError, '地图段'):
            self.review()
        self.shots[1]['start'] = 1
        self.caps[0]['text'] = '从地图去看这个县'
        self.caps[1]['text'] += '。下一站想看哪座城？把地名留在评论里。'
        with self.assertRaisesRegex(ValueError, '地图段'):
            self.review()

    def test_name_steps_use_aligned_cues_in_order(self):
        reveals,card,_ = self.review()
        self.assertEqual([s['at'] for s in reveals[0]['items']],[1,2])
        self.assertEqual(reveals[0]['style'], 'place-name')
        self.assertEqual(reveals[0]['title'], '')
        self.assertEqual([s['text'] for s in reveals[0]['items']], ['渡口县','江州'])
        self.assertAlmostEqual(card['start'],4.45)
        steps = self.plan['coverage']['城名沿革']['steps']
        steps.reverse()
        with self.assertRaisesRegex(ValueError,'依次'):
            self.review()
        steps.reverse()
        steps[0]['mention']='江州'
        with self.assertRaisesRegex(ValueError,'原句'):
            self.review()

    def test_outro_checks_source_length_real_wave_and_repeated_invitation(self):
        self.caps[3]['text']='下一站想看哪座城？'
        with self.assertRaisesRegex(ValueError,'片头邀约'):
            self.review()
        self.caps[3]['text']='你还想带孩子去哪条街'
        self.plan['ending']['credits']=['一']*4
        with self.assertRaisesRegex(ValueError,'短署名'):
            self.review()
        self.plan['ending']['credits']=['资料与摄影']
        self.sound(gap=True)
        with self.assertRaisesRegex(ValueError,'长停顿'):
            self.review()
        self.assertFalse(repeated_invitation(['再走上这座桥'],['再走上这座桥']))

    def test_trailing_quiet_is_reused_for_end_card(self):
        with wave.open(str(self.audio),'wb') as stream:
            stream.setparams((1,2,8000,0,'NONE',''))
            stream.writeframes(b'\0\x20'*32000 + bytes(5*16000))
        _,card,report=story_review(self.plan,self.caps,self.ids,self.shots,self.audio,9)
        self.assertEqual((card['start'],card['end']),(4.45,8.45))
        self.assertEqual(report['ending']['long_pauses'],[])
