# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
import json
from html.parser import HTMLParser
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote
import wave


class ListeningIndex(HTMLParser):
    def __init__(self):
        super().__init__()
        self.starts = []
        self.src = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'audio':
            self.src = values['src']
        if tag == 'button':
            self.starts.append(float(values['data-start']))


class CityCaptions(unittest.TestCase):
    def test_bilingual_srt_cleans_primary_line_once_and_leaves_translation_alone(self):
        script = Path(__file__).resolve().parents[1] / 'city_captions.py'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'captions.json'
            cue = dict(start=0, end=1, text='旧城  ·  新城，气温-5°C。', keywords=['旧城  ·  新城'],
                       en="It's -5°C in 武汉, isn't it?")
            source.write_text(json.dumps({'captions': [cue]}))
            subprocess.run([sys.executable, str(script), str(source), '--output', str(root)], check=True)
            bilingual = (root / '中英双语字幕.srt').read_text()
            self.assertIn('旧城 · 新城 气温-5°C\n' + cue['en'], bilingual)
            self.assertIn(cue['en'], (root / '英文字幕.srt').read_text())

    def test_repeated_names_use_final_audio_through_symlinked_directory(self):
        script = Path(__file__).resolve().parents[1] / 'city_captions.py'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / 'projects' / '本期'
            real.mkdir(parents=True)
            alias = root / '当前'
            alias.symlink_to(real, target_is_directory=True)
            audio = root / '本期 #1.wav'
            with wave.open(str(audio), 'wb') as stream:
                stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(bytes(32000))
            cues = [{'start': 0, 'end': .5, 'text': '到了县城', 'en': 'We arrive in town.'},
                    {'start': 1, 'end': 2, 'text': '回到县城去', 'en': 'Back to town.'}]
            src = root / 'aligned.json'
            src.write_text(json.dumps({'captions': cues}))
            target = alias / '字幕'
            args = [sys.executable, str(script), str(src), '--audio', str(audio),
                    '--output', str(target), '--term', '县城']
            subprocess.run(args, check=True)
            page = ListeningIndex()
            page.feed((target / '地名逐句试听.html').read_text())
            self.assertEqual(page.starts, [0, .8])
            self.assertEqual((target / unquote(page.src)).resolve(), audio.resolve())
            bilingual = (target / '中英双语字幕.srt').read_text()
            english = (target / '英文字幕.srt').read_text()
            self.assertEqual(english, bilingual.replace('到了县城\n', '').replace('回到县城去\n', ''))
            self.assertIn('We arrive in town.\n', english)
            del cues[1]['en']
            src.write_text(json.dumps({'captions': cues}))
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
            self.assertEqual((target / '英文字幕.srt').read_text(), english)
