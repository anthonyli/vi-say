# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
import array
import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audio_timing import ffmpeg
from check_recorded_edit import check, validate_plan
from render_captions import ass_text, srt_text
from render_recorded_edit import prepare_outro, render
from revise_delivery import digest
from prepare_recording import validate_edit_policy, validate_continuous_ranges


class RecordedEditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plan = self.root/'plan.json'
        self.video = self.root/'video.mp4'
        self.srt = self.root/'captions.srt'
        self.doc = {
            'schema_version': 1, 'fps': 30, 'duration': 10,
            'keywords': ['预览'], 'keywordsEn': ['preview'],
            'captions': [
                {'start': .1, 'end': 1, 'text': '先看预览', 'en': 'First, watch the preview.'},
                {'start': 3.2, 'end': 4, 'text': '今天分享就到这里', 'en': "That's all for today."},
                {'start': 5, 'end': 6, 'text': '有想法 欢迎留言', 'en': 'Leave a comment.'},
                {'start': 6, 'end': 7, 'text': '想看更多 记得关注', 'en': 'Follow for more.'},
                {'start': 7, 'end': 8, 'text': '觉得有用 记得点赞', 'en': 'Give it a like.'},
                {'start': 8, 'end': 9, 'text': '我们下期见', 'en': 'See you next time.'},
            ],
            'playback': [{'start': 1.4, 'end': 3.0, 'intro': {'start': .1, 'end': 1},
                          'embedded_captions': True}],
            'outro': {'template': 'community-outro-v1', 'closing': {'start': 3.2, 'end': 4},
                      'transition': {'start': 4.2, 'end': 4.9, 'name': 'gl:GridFlip'},
                      'narration': {'start': 5, 'end': 9},
                      'actions': [{'anchor': '留言', 'at': 5.5}, {'anchor': '关注', 'at': 6.5},
                                  {'anchor': '点赞', 'at': 7.5}]},
        }

    def write_plan(self):
        self.plan.write_text(json.dumps(self.doc, ensure_ascii=False))
        cues, _ = validate_plan(self.doc)
        self.srt.write_text(srt_text(cues))

    def encode(self, video_duration=10, quiet=False, mute_playback=False):
        args = [ffmpeg(), '-v', 'error', '-y', '-f', 'lavfi', '-i',
                f'color=c=blue:s=64x64:r=30:d={video_duration}', '-f', 'lavfi', '-i', 'sine=d=10:r=48000:f=330']
        if quiet:
            args += ['-af', "volume=0:enable='gte(t,5)'"]
        if mute_playback:
            args += ['-af', "volume=0:enable='between(t,1.3,3.08)'"]
        subprocess.run([*args, '-c:v', 'libx264', '-c:a', 'aac', str(self.video)], check=True)

    def test_playback_itself_requires_sound_unless_explicitly_silent(self):
        self.write_plan()
        self.encode(mute_playback=True)
        self.assertEqual(check(self.plan, self.video, self.srt)['errors'],
                         ['Rendered MP4 has no audible signal in playback 1'])
        self.doc['playback'][0]['audible'] = False
        self.write_plan()
        self.assertTrue(check(self.plan, self.video, self.srt)['complete'])
        self.doc['playback'][0]['audible'] = 'false'
        with self.assertRaisesRegex(ValueError, 'audible'):
            validate_plan(self.doc)

    def test_without_outro_preserves_portrait_and_landscape(self):
        self.doc.pop('outro')
        self.doc.update(duration=1, playback=[], captions=self.doc['captions'][:1])
        self.plan.write_text(json.dumps(self.doc))
        audio = self.root/'audio.wav'
        subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'sine=d=1:r=48000',
                        str(audio)], check=True)
        for size in ('360x640', '640x360'):
            with self.subTest(size=size):
                body = self.root/f'body-{size}.mov'
                movie, srt = self.root/f'{size}.mp4', self.root/f'{size}.srt'
                subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i',
                                f'color=c=blue:s={size}:d=1:r=30', '-c:v', 'libx264', str(body)],
                               check=True)
                render(self.plan, body, audio, movie, srt)
                self.assertTrue(check(self.plan, movie, srt)['complete'])
                info = subprocess.run([ffmpeg(), '-hide_banner', '-i', str(movie), '-vf',
                                       'showinfo=checksum=0', '-frames:v', '1', '-an', '-f', 'null', '-'],
                                      capture_output=True, text=True, check=True)
                self.assertIn(f's:{size} ', info.stderr)

    def outro_captions(self):
        cues, _ = validate_plan(self.doc)
        with tempfile.TemporaryDirectory(dir=self.root) as tmp, patch('render_recorded_edit.run'), \
                patch('render_recorded_edit.subprocess.run'):
            prepare_outro(self.video, self.doc, cues, 126, Path(tmp), None)
            return json.loads((Path(tmp)/'outro.json').read_text())['captions']

    def test_outro_includes_the_rest_of_a_caption_crossing_the_transition(self):
        self.doc['captions'].insert(2, {'start': 4.1, 'end': 4.5, 'text': '下次见', 'en': 'See you.'})
        cue = self.outro_captions()[0]
        self.assertEqual((cue['text'], cue['start']), ('下次见', 0))
        self.assertEqual(cue['end'], .3)
        self.doc['captions'][2]['end'] = 4.2
        self.assertEqual(len(self.outro_captions()), 4)

    def test_outro_inherits_template_keywords_only_for_unspecified_languages(self):
        for use_project_words in (True, False):
            if not use_project_words:
                self.doc.pop('keywords')
                self.doc.pop('keywordsEn')
            self.doc['captions'][3].update(keywords=['更多'], keywordsEn=[])
            self.doc['captions'][4].update(keywords=[], keywordsEn=['Give'])
            self.doc['captions'][5].update(keywords=['下期'])
            first, second, third, last = self.outro_captions()
            self.assertNotIn('keywords', first)
            self.assertNotIn('keywordsEn', first)
            self.assertEqual((second['keywords'], second['keywordsEn']), (['更多'], []))
            self.assertEqual((third['keywords'], third['keywordsEn']), ([], ['Give']))
            self.assertNotIn('keywordsEn', last)

    def test_bilingual_caption_generation_highlights_both_lines(self):
        cues, _ = validate_plan(self.doc)
        srt = srt_text(cues)
        self.assertIn('先看预览\nFirst, watch the preview.', srt)
        ass = ass_text(cues)
        self.assertIn(r'{\1c&H8CE1FF&}预览', ass)
        self.assertIn(r'{\1c&H8CE1FF&}preview', ass)

    def test_wrong_timing_and_incomplete_outro_are_rejected(self):
        mutations = [
            (lambda d: d['captions'][0].pop('en'), 'one English line'),
            (lambda d: d['playback'][0].update(start=.8), 'before playback'),
            (lambda d: d['playback'][0].update(end=3.7), 'embedded captions'),
            (lambda d: d['outro']['transition'].update(start=3.8), 'closing line before'),
            (lambda d: d['outro']['transition'].update(name='hard cut'), 'implemented GL'),
            (lambda d: d['outro'].update(actions=d['outro']['actions'][1:]), 'template order'),
            (lambda d: d['captions'].pop(), 'complete fixed narration'),
        ]
        for mutate, message in mutations:
            changed = copy.deepcopy(self.doc)
            mutate(changed)
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                validate_plan(changed)

    def test_original_playback_needs_no_invented_intro_or_outro(self):
        self.doc.pop('outro')
        self.doc['playback'][0].pop('intro')
        for voice in ({}, {'mode': 'original'}, {'mode': 'current_recording'}):
            self.doc['voice'] = voice
            cues, audible = validate_plan(self.doc)
            self.assertTrue(cues)
            self.assertFalse(any('intro' in item[2] for item in audible))
        self.doc['playback'][0]['intro'] = {}
        with self.assertRaisesRegex(ValueError, 'intro.start'):
            validate_plan(self.doc)

    def test_original_playback_still_rejects_overlapping_windows(self):
        self.doc['playback'] = [
            {'start': 1.4, 'end': 3, 'embedded_captions': True},
            {'start': 2.5, 'end': 3, 'embedded_captions': True},
        ]
        with self.assertRaisesRegex(ValueError, 'non-overlapping'):
            validate_plan(self.doc)

    def test_real_export_and_duplicate_srt_check(self):
        self.write_plan()
        self.encode()
        self.assertTrue(check(self.plan, self.video, self.srt)['complete'])
        self.srt.write_text('wrong cue')
        self.assertIn('Delivered SRT differs', ' '.join(check(self.plan, self.video, self.srt)['errors']))

    def test_audio_tail_cannot_hide_missing_video_frames(self):
        self.write_plan()
        self.encode(video_duration=6)
        self.assertIn('frame count differs', ' '.join(check(self.plan, self.video, self.srt)['errors']))

    def test_silent_outro_is_rejected_even_with_captions_and_audio_track(self):
        self.write_plan()
        self.encode(quiet=True)
        self.assertIn('no audible signal in outro', ' '.join(check(self.plan, self.video, self.srt)['errors']))

    def test_current_source_voice_requires_real_pcm_and_matching_generation(self):
        self.encode()
        reference = self.root/'voice.wav'
        report = self.root/'voice.generation.json'
        subprocess.run([ffmpeg(), '-v', 'error', '-ss', '2.0', '-i', str(self.video), '-map', '0:a:0',
                        '-t', '1.0', '-ar', '24000', '-ac', '1', '-c:a', 'pcm_s16le', str(reference)],
                       check=True)
        report.write_text(json.dumps({'voice_identity': {'reference_audio_sha256': digest(reference)}}))
        self.doc['voice'] = {'mode':'current_recording', 'reference_audio':reference.name,
                             'generation_reports':[report.name],
                             'excerpt':{'source':self.video.name,'start':2.,'end':3.}}
        self.write_plan()
        self.assertTrue(check(self.plan)['complete'])
        report.write_text(json.dumps({'engine': 'system-default', 'voice_identity': {}}))
        with self.assertRaisesRegex(ValueError, 'different reference'):
            check(self.plan)
        report.write_text(json.dumps({'voice_identity': {'reference_audio_sha256': 'wrong-reference'}}))
        with self.assertRaisesRegex(ValueError, 'different reference'):
            check(self.plan)
        report.write_text(json.dumps({'voice_identity': {'reference_audio_sha256': digest(reference)}}))
        self.doc['voice']['excerpt']['start'] = 1.
        self.write_plan()
        with self.assertRaisesRegex(ValueError, 'current-recording excerpt'):
            check(self.plan)


class RecordingMasterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root/'source.mov'

    def make_source(self, *, video=1, sound=1, offset=0, tracks=(440,)):
        args = [ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', f'testsrc2=s=80x64:r=30:d={video}']
        for hz in tracks:
            args += ['-itsoffset', str(offset), '-f', 'lavfi', '-i', f'sine=d={sound}:r=48000:f={hz}']
        for index in range(len(tracks) + 1):
            args += ['-map', str(index)]
        subprocess.run([*args, '-c:v', 'libx264', '-c:a', 'pcm_s16le', str(self.source)], check=True)

    def prepare(self, name, end=1, **options):
        edl = self.root/'edit.json'
        edl.write_text(json.dumps({'source': self.source.name, 'segments': [{'in': 0, 'out': end}],
                                   'continuous_ranges': [{'in': 0, 'out': end, 'reason': '保留完整演示'}],
                                   **options}))
        entry = Path(__file__).resolve().parents[1]/'prepare_recording.py'
        return subprocess.run([sys.executable, str(entry), str(edl), '--output-dir', str(self.root/name)],
                              capture_output=True, text=True)

    def samples(self, name):
        with wave.open(str(self.root/name/'narration.wav')) as wav:
            self.assertEqual((wav.getframerate(), wav.getnchannels()), (48000, 2))
            data = array.array('h', wav.readframes(wav.getnframes()))
        if sys.byteorder != 'little':
            data.byteswap()
        return data[::2]

    def test_audio_start_offset_is_preserved_in_the_edited_wav(self):
        self.make_source(offset=.5)
        result = self.prepare('aligned')
        self.assertEqual(result.returncode, 0, result.stderr)
        samples = self.samples('aligned')
        self.assertEqual(len(samples), 48000)
        first = next(i for i, value in enumerate(samples) if abs(value) > 100)
        self.assertAlmostEqual(first, 24000, delta=5)

    def test_source_audio_tail_cannot_extend_protected_video(self):
        self.make_source(sound=1.1)
        result = self.prepare('missing', end=32/30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('source video', result.stderr)
        self.assertFalse((self.root/'missing').exists())
        result = self.prepare('valid')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.samples('valid')), 48000)

    def test_multitrack_default_warning_and_explicit_selection_or_mix(self):
        self.make_source(tracks=(440, 880))
        for name, options, tracks in [('default', {}, [0]), ('system', {'audio_tracks': [1]}, [1]),
                                      ('mixed', {'audio_tracks': [0, 1]}, [0, 1])]:
            result = self.prepare(name, **options)
            self.assertEqual(result.returncode, 0, result.stderr)
            if name == 'default':
                self.assertIn('audio_tracks', result.stderr)
            mapping = json.loads((self.root/name/'edit-map.json').read_text())
            self.assertEqual(mapping['audio_tracks'], tracks)
            samples = self.samples(name)
            for index, hz in enumerate((440, 880)):
                power = sum(x * math.sin(2 * math.pi * hz * i / 48000)
                            for i, x in enumerate(samples)) / len(samples)
                self.assertEqual(abs(power) > 100, index in tracks)
        for tracks in ([], [0, 0], [-1], [2], [True], '0'):
            result = self.prepare('invalid', audio_tracks=tracks)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('audio_tracks', result.stderr)

    def test_continuous_actions_survive_adjacent_segments_but_not_edits_inside(self):
        windows = [{'in': 1, 'out': 3, 'reason': '点击保存直到结果出现'}]
        segments = [
            {'source_in': 0, 'source_out': 2, 'output_in': 0, 'output_out': 2, 'speed': 1},
            {'source_in': 2, 'source_out': 4, 'output_in': 2, 'output_out': 4, 'speed': 1},
        ]
        mapped = validate_continuous_ranges(windows, segments, 30)
        self.assertEqual((mapped[0]['output_in'], mapped[0]['output_out']), (1, 3))
        for change in ('gap', 'speed', 'repeat', 'missing', 'inserted'):
            altered = copy.deepcopy(segments)
            if change == 'gap':
                altered[1]['source_in'] = 2.1
            elif change == 'speed':
                altered[1]['speed'] = 1.1
            elif change == 'repeat':
                altered.append(copy.deepcopy(altered[0]))
            elif change == 'missing':
                altered.pop()
            else:
                altered[1]['output_in'] = 3
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'Continuous range'):
                validate_continuous_ranges(windows, altered, 30)
        for invalid in ({'in': 1, 'out': 3}, {'in': 1, 'out': float('nan'), 'reason': 'demo'}):
            with self.assertRaises(ValueError):
                validate_continuous_ranges([invalid], segments, 30)

    def test_source_preserving_policy_and_explicit_editorial_override(self):
        segments = [{'in': 0, 'out': 1}, {'in': 2, 'out': 3}]
        self.assertEqual(validate_edit_policy({'segments': segments}), 'source_preserving')
        for invalid in (list(reversed(segments)), [{'in': 0, 'out': 1}, {'in': .5, 'out': 2}],
                        [{'in': 0, 'out': 1, 'speed': 1.12}]):
            with self.subTest(segments=invalid), self.assertRaises(ValueError):
                validate_edit_policy({'segments': invalid})
            with self.assertRaisesRegex(ValueError, 'user_request'):
                validate_edit_policy({'edit_mode': 'editorial', 'segments': invalid})
            self.assertEqual(validate_edit_policy({'edit_mode': 'editorial', 'segments': invalid,
                                                   'user_request': '重组素材并适当加速'}), 'editorial')
        with self.assertRaisesRegex(ValueError, 'edit_mode'):
            validate_edit_policy({'edit_mode': 'typo', 'segments': segments})

    def test_short_cuts_keep_frame_count_and_exact_pcm(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, edl, out = root/'source.mp4', root/'edit.json', root/'result'
            subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=80x64:r=29.97:d=3',
                            '-f', 'lavfi', '-i', 'sine=d=3:r=44100:f=290',
                            '-c:v', 'libx264', '-c:a', 'aac', str(source)], check=True)
            data = {'source': source.name, 'fps': 30,
                    'edit_mode': 'editorial', 'user_request': '测试显式变速剪辑',
                    'filler_cuts': [{'in': .4, 'out': .6, 'text': '然后'}],
                    'segments': [{'in': 0, 'out': .4}, {'in': .6, 'out': .8},
                                 {'in': 1.2, 'out': 2, 'speed': 1.12}]}
            edl.write_text(json.dumps(data))
            entry = Path(__file__).resolve().parents[1]/'prepare_recording.py'
            command = [sys.executable, str(entry), str(edl), '--output-dir']
            subprocess.run([*command, str(out)], check=True, capture_output=True)
            details = json.loads((out/'edit-map.json').read_text())
            self.assertEqual(sum(x['frames'] for x in details['segments']), 39)
            with wave.open(str(out/'narration.wav'), 'rb') as audio:
                self.assertEqual(audio.getnframes(), 39 * 1600)
            data['segments'][0]['out'] = .5
            edl.write_text(json.dumps(data))
            failure = subprocess.run([*command, str(root/'rejected')], capture_output=True, text=True)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn('overlaps reviewed filler cut', failure.stderr)
            # Ordinary edits need no mode or authorization fields and preserve source speed.
            data.pop('edit_mode')
            data.pop('user_request')
            data['segments'][0]['out'] = .4
            edl.write_text(json.dumps(data))
            failure = subprocess.run([*command, str(root/'retime-rejected')], capture_output=True, text=True)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn('require speed=1', failure.stderr)
            self.assertFalse((root/'retime-rejected').exists())
            data['segments'][2]['speed'] = 1
            data['continuous_ranges'] = [{'in': 1.2, 'out': 2, 'reason': '完整演示操作'}]
            edl.write_text(json.dumps(data))
            original = root/'original'
            subprocess.run([*command, str(original)], check=True, capture_output=True)
            mapping = json.loads((original/'edit-map.json').read_text())
            self.assertEqual(mapping['edit_mode'], 'source_preserving')
            self.assertEqual(sum(x['frames'] for x in mapping['segments']), 42)
            self.assertEqual(mapping['continuous_ranges'][0]['output_in'], .6)
            with wave.open(str(original/'narration.wav'), 'rb') as audio:
                self.assertEqual(audio.getnframes(), 42 * 1600)
            data['segments'][2]['in'] = 1.3
            edl.write_text(json.dumps(data))
            failure = subprocess.run([*command, str(root/'demo-rejected')], capture_output=True, text=True)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn('Continuous range', failure.stderr)
            self.assertFalse((root/'demo-rejected').exists())


if __name__ == '__main__':
    unittest.main()
