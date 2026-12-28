# SPDX-License-Identifier: Apache-2.0
import hashlib
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_pacing import audit_pace, extend, find_breaths, pace


class CityPacing(unittest.TestCase):
    def test_patch_preserves_recorded_speech(self):
        rate = 24000
        raw = np.full(rate*2, 3300, dtype='<i2')
        raw[22080:25920] = 4
        cues = [{'id': str(i), 'text': text, 'start': i, 'end': i+1,
                 'characters': [{'char': text[0], 'start': i+.12, 'end': i+.2}],
                 'speechEnd': i+.92, 'en': 'Over the river.'}
                for i, text in enumerate(('二〇二六。', '过桥了。'))]
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            voice, aligned = folder/'voice.wav', folder/'captions.json'
            dest = folder/'paced'
            with wave.open(str(voice), 'wb') as f:
                f.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
                f.writeframes(raw.tobytes())
            source = hashlib.sha256(voice.read_bytes()).hexdigest()
            aligned.write_text(json.dumps(dict(audio_sha256=source, duration=2, captions=cues,
                                               characters=[x for c in cues for x in c['characters']])))
            report = pace(voice, aligned, dest, target=7/2.25)
            self.assertEqual(report['pauses'], 1)
            self.assertEqual(report['duration'], 2.25)
            with wave.open(str(dest/'旁白.wav'), 'rb') as w:
                samples = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2')
            point = json.loads((dest/'停顿.json').read_text())['edits'][0]['at']
            np.testing.assert_array_equal(np.r_[samples[:point], samples[point+6000:]], raw)
            timed = json.loads((dest/'对齐字幕.json').read_text())
            self.assertEqual(timed['captions'][1]['start'], 1.25)
            self.assertEqual(timed['characters'][1]['start'], 1.37)
            self.assertEqual(timed['audio_sha256'], hashlib.sha256((dest/'旁白.wav').read_bytes()).hexdigest())
            self.assertEqual(source, hashlib.sha256(voice.read_bytes()).hexdigest())
            with self.assertRaises(FileExistsError):
                pace(voice, aligned, dest, target=7/2.25)
            with self.assertRaisesRegex(ValueError, '绑定'):
                pace(dest/'旁白.wav', aligned, folder/'invalid')

    def test_word_middle_is_never_chosen_for_duration(self):
        pcm = np.full(48000, 4000, dtype='<i2')
        pcm[12000:18000] = 0
        self.assertFalse(find_breaths(pcm, 24000, [(1.4, .24, 'a')]))
        with self.assertRaisesRegex(ValueError, '换气'):
            extend(pcm, 24000, [], 1200)


class PaceAudit(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.plan = dict(audio='mix.wav', voice_only='dry.wav', captions='captions.json')

    def recording(self, *, rate=24000, width=2, pause=.46, text='二〇二六，走过这条河。',
                  seconds=8, tail=0, hold=0, signal=3000):
        pcm = np.full(rate*(seconds+tail+hold), signal, dtype='<i4')
        for start in (.8, 2.8, 4.8):
            pcm[round(start*rate):round((start+pause)*rate)] = 0
        pcm[6*rate:(6+hold)*rate] = 0
        # Inverted stereo catches cancellation if channels are averaged before RMS.
        stereo = np.column_stack([pcm, -pcm])
        raw = stereo.view('u1').reshape(-1, 4)[:, :width].tobytes()
        dry = self.base / 'dry.wav'
        with wave.open(str(dry), 'wb') as wav:
            wav.setparams((2, width, rate, 0, 'NONE', 'not compressed'))
            wav.writeframes(raw)
        cues = [dict(start=i*2, end=(i+1)*2 if i < 3 else seconds+hold, text=text) for i in range(4)]
        doc = dict(captions=cues, audio_sha256=hashlib.sha256(dry.read_bytes()).hexdigest())
        (self.base / 'captions.json').write_text(json.dumps(doc))
        return doc

    def test_measures_bound_dry_track_and_ignores_credits_and_long_holds(self):
        for rate, width in ((22050, 2), (44100, 3), (48000, 4)):
            with self.subTest(rate=rate, width=width):
                self.recording(rate=rate, width=width, tail=7, hold=2)
                report = audit_pace(self.plan, self.base)
                self.assertEqual(report['characters'], 36)
                self.assertEqual(report['seconds'], 8)
                self.assertEqual(report['excluded_holds'], 2)
                self.assertEqual(report['chars_per_second'], 4.5)
                self.assertEqual(report['pause_median'], .46)
                self.assertEqual(report['pauses'], 3)
                self.assertAlmostEqual(report['chars_per_active_second'], 36/6.62, places=3)
                json.dumps(report, allow_nan=False)

    def test_fast_speech_and_short_breaths_fail_independently(self):
        for text, pause, message in (('二〇二六，走过这条河。', .31, '换气过短'),
                                     ('二〇二六，走过这条小河边。', .46, '口播过快')):
            with self.subTest(message=message):
                doc = self.recording(text=text, pause=pause, tail=4, hold=2)
                with self.assertRaisesRegex(ValueError, message):
                    audit_pace(self.plan, self.base, aligned=doc)
                explicit = dict(self.plan, pacing=dict(target=5.5, pause=.31))
                self.assertEqual(audit_pace(explicit, self.base)['pause_median'], pause)

    def test_dry_take_fallback_and_rejection_of_stale_alignment(self):
        doc = self.recording()
        no_mix = dict(audio='dry.wav', captions='captions.json')
        self.assertEqual(audit_pace(no_mix, self.base), audit_pace(self.plan, self.base))
        self.recording(rate=16000)
        with self.assertRaisesRegex(ValueError, '绑定'):
            audit_pace(self.plan, self.base, aligned=doc)

    def test_no_false_pass_on_unmeasurable_voice_or_bad_reference(self):
        self.recording(signal=0)
        with self.assertRaisesRegex(ValueError, '可测发音'):
            audit_pace(self.plan, self.base)
        self.recording(pause=0, seconds=17)
        with self.assertRaisesRegex(ValueError, '未测到句间换气'):
            audit_pace(self.plan, self.base)
        for bad in (False, dict(target=0), dict(pause=float('nan')), dict(target=True), dict(extra=True)):
            with self.assertRaisesRegex(ValueError, 'pacing'):
                audit_pace(dict(self.plan, pacing=bad), self.base)
