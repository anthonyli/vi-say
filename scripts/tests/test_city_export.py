# SPDX-License-Identifier: Apache-2.0
"""Test offline city export with generated, local fixtures."""
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_export import FrozenStore, export, interval, metadata, mux
from city_live import assemble
from city_live_assets import Store
from audio_timing import ffmpeg, count_frames_and_secs


class TestCityExport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.doc = dict(duration=2, fps=24, title='a #b=1\n</script>', shots=[dict(first=0)],
                        live=dict(chapters=[[0, 'Intro'], [.5, 'Main'], [1.5, 'End']]))
        raw = io.BytesIO()
        with wave.open(raw, 'wb') as track:
            track.setparams((1, 2, 24000, 0, 'NONE', ''))
            track.writeframes(bytes(96000))
        self.wav = raw.getvalue()
        store = Store(self.root / 'store')
        store.add('model', b'abc', raw=True)
        store.add('audio', self.wav)
        self.html = self.root / 'index.html'
        self.program = self.root / 'player.js'
        self.program.write_text('window.originalCodeRan = true;')
        assemble(store, self.doc, self.program, self.html)

    def test_repack_data_without_executing_or_copying_old_player(self):
        store = FrozenStore(self.html.read_bytes())
        self.assertEqual(store.doc, self.doc)
        self.assertEqual(store.audio(), self.wav)
        new = self.root / 'new.html'
        self.program.write_text('window.currentPlayer = true;')
        assemble(store, self.doc, self.program, new)
        self.assertIn(b'currentPlayer', new.read_bytes())
        self.assertNotIn(b'originalCodeRan', new.read_bytes())
        self.assertNotIn(self.doc['title'].encode(), new.read_bytes())
        self.assertEqual(FrozenStore(new.read_bytes()).audio(), self.wav)

    def test_reject_missing_or_injected_block_and_invalid_audio(self):
        src = self.html.read_bytes()
        for bad in (b'<html>', src.replace(b'id="part-0"', b'id="part-1"'),
                    src.replace(b'id="part-0">', b'id="part-0"><script>')):
            with self.assertRaises(ValueError):
                FrozenStore(bad)
        store = FrozenStore(src)
        store.doc['duration'] += .5
        with self.assertRaisesRegex(ValueError, '时长'):
            store.audio()

    def test_half_open_interval_and_chapter_times(self):
        self.assertEqual(interval(self.doc, .001, 1), (1, 24))
        self.assertEqual(interval(self.doc), (0, 48))
        for pair in [(-1, 1), (0, 3), (.01, .02), (1, 1), (float('nan'), 1)]:
            with self.assertRaises(ValueError):
                interval(self.doc, *pair)
        text = metadata(self.doc, 24, 42)
        self.assertIn(r'a \#b\=1 </script>', text)
        self.assertNotIn('Intro', text)
        self.assertIn('START=0\nEND=500\ntitle=Main', text)
        self.assertIn('START=500\nEND=750\ntitle=End', text)

    def test_protect_both_existing_outputs_before_render(self):
        target = self.root / 'test.mp4'
        for existing in (target, target.with_suffix('.timeline.json')):
            existing.write_bytes(b'keep')
            with self.assertRaises(FileExistsError):
                export(self.html, target)
            self.assertEqual(existing.read_bytes(), b'keep')
            existing.unlink()

    def test_mux_exact_frame_count_and_last_timestamp(self):
        (self.root / 'audio.wav').write_bytes(self.wav)
        subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'color=s=128x72:r=24',
                        '-frames:v', '12', '-c:v', 'libx264', '-bf', '0', '-f', 'h264',
                        str(self.root / 'video.h264')], check=True)
        movie = mux(self.root, self.doc, 12, 24)
        self.assertEqual(count_frames_and_secs(movie)[0], 12)
        movie.unlink()
        with self.assertRaisesRegex(ValueError, '预期 13'):
            mux(self.root, self.doc, 12, 25)
