# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""The documented recording check must expose the same result to shell scripts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from audio_timing import ffmpeg
from render_captions import srt_text


class RecordingCheckCLI(unittest.TestCase):
    def test_media_failure_reaches_production_exit_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, movie, srt = root / 'plan.json', root / 'movie.mp4', root / 'captions.srt'
            cues = [dict(start=.1, end=.8, text='听一下', en='Listen.')]
            plan.write_text(json.dumps(dict(schema_version=1, fps=30, duration=2, captions=cues,
                                            playback=[dict(start=1, end=2, embedded_captions=True,
                                                           intro=dict(start=.1, end=.8))])))
            srt.write_text(srt_text(cues))
            for quiet, status in ((True, 1), (False, 0)):
                with self.subTest(quiet=quiet):
                    subprocess.run([ffmpeg(), '-v', 'error', '-y', '-f', 'lavfi', '-i',
                                    'color=s=32x32:r=30:d=2', '-f', 'lavfi', '-i', 'sine=d=2:r=48000',
                                    '-af', "volume=0:enable='lt(t,0.9)'" if quiet else 'anull',
                                    '-c:v', 'libx264', '-c:a', 'aac', str(movie)], check=True)
                    reports = []
                    for entry in ([SCRIPTS / 'check_recorded_edit.py'],
                                  [SCRIPTS / 'production.py', 'check-recorded-edit']):
                        result = subprocess.run([sys.executable, *entry, plan, '--video', movie, '--srt', srt],
                                                capture_output=True, text=True)
                        self.assertEqual(result.returncode, status, result.stderr or result.stdout)
                        reports.append(json.loads(result.stdout))
                    self.assertEqual(reports[0], reports[1])
                    self.assertTrue(reports[0]['media_checked'])
                    self.assertEqual(reports[0]['complete'], not quiet)
                    if quiet:
                        self.assertIn('playback 1 intro', ' '.join(reports[0]['errors']))
