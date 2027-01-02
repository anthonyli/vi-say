# SPDX-License-Identifier: Apache-2.0
"""A one-frame tear must remain distinguishable from a cut and ordinary travel."""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audio_timing import ffmpeg
from city_flicker import flash_box, main, scan, scan_frames


class SingleFrameAnomaly(unittest.TestCase):
    def test_dark_and_light_blocks_with_offset_and_unsigned_pixels(self):
        for base, ink in [(235, 12), (12, 235)]:
            with self.subTest(base=base):
                page = np.full((49, 101), base, dtype=np.uint8)
                middle = page.copy()
                middle[10:18, 22:30] = ink
                x, y, width, height = flash_box(page, middle, page)
                self.assertTrue(x <= 26 < x + width and y <= 14 < y + height)

    def test_moving_edge_running_object_and_fade(self):
        page = np.zeros((64, 96), dtype=np.uint8)
        self.assertIsNone(flash_box(page, page + 100, page + 200))
        self.assertIsNone(flash_box(page, page + 230, page + 230))
        for dx in (3, 12):
            stills = []
            for i in range(3):
                image = page.copy()
                x = 20 + i * dx
                image[24:36, x:x + 12] = 230
                stills.append(image)
            self.assertIsNone(flash_box(*stills))

    def test_skip_both_sides_of_cuts_keep_interval_boundaries(self):
        dark = np.zeros((24, 24), dtype=np.uint8)
        seq = [dark + 210 * (i % 2) for i in range(10)]
        report = scan_frames(iter(seq), 10, cuts=[5], start=.2, end=.8)
        self.assertEqual(report['checked_frames'], 4)
        self.assertEqual([c['frame'] for c in report['candidates']], [2, 3, 6, 7])
        self.assertEqual(report['candidates'][2]['time'], .6)
        self.assertEqual(report['visual_acceptance'], 'not_assessed')

    def test_bad_inputs_do_not_create_empty_success(self):
        page = np.zeros((12, 16), dtype=np.uint8)
        with self.assertRaises(ValueError):
            flash_box(page, page[:, 1:], page)
        with self.assertRaises(ValueError):
            scan_frames(iter([page, page]), 24)


class MovieScan(unittest.TestCase):
    def test_scan_real_mp4_at_nonzero_seek_and_with_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            movie, timeline, report = [folder / name for name in ('clip.mp4', 'frames.json', 'report.json')]
            data = np.full((48, 64, 96), 230, dtype=np.uint8)
            data[27, 8:32, 24:40] = 12
            data[30] = data[27]
            data[34] = data[27]
            subprocess.run([ffmpeg(), '-nostdin', '-v', 'error', '-f', 'rawvideo', '-s', '96x64',
                            '-pix_fmt', 'gray', '-r', '10', '-i', '-', '-pix_fmt', 'yuv420p',
                            '-c:v', 'mpeg4', '-q:v', '2', str(movie)], input=data.tobytes(), check=True)
            fields = dict(fps=10, shots=[dict(first=0), dict(first=30)],
                          credits=dict(cards=[dict(first=35)]))
            timeline.write_text(json.dumps(dict(props=fields)), encoding='utf-8')
            argv = [str(movie), '--timeline', str(timeline), '--start', '2.7',
                    '--end', '3.5', '--output', str(report)]
            with contextlib.redirect_stdout(io.StringIO()):
                main(argv)
            result = json.loads(report.read_text(encoding='utf-8'))
            self.assertEqual([c['frame'] for c in result['candidates']], [27])
            self.assertEqual(result['candidates'][0]['time'], 2.7)
            self.assertEqual(result['checked_frames'], 5)
            self.assertEqual(scan(movie, cuts=[28, 30, 35])['candidate_count'], 0)
            timeline.write_text(json.dumps(dict(fields, sha256='0' * 64)))
            with self.assertRaisesRegex(ValueError, '另一份视频'):
                scan(movie, timeline=timeline)
            fields['fps'] = 25
            timeline.write_text(json.dumps(fields))
            with self.assertRaisesRegex(ValueError, '帧率不一致'):
                scan(movie, timeline=timeline)
            with self.assertRaisesRegex(ValueError, '检测区间'):
                scan(movie, start=3, end=2)
            original = movie.read_bytes()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                main([str(movie), '--output', str(movie)])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(movie.read_bytes(), original)
