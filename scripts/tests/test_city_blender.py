# SPDX-License-Identifier: Apache-2.0
"""Street lighting, camera alignment and explicit still checks."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import city_blender
from preview_versions import file_hash


class CityBlender(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def timeline(self, **roam):
        props = json.dumps({'props': {'roam': roam}})
        (self.root / 'timeline.js').write_text(f'window.viSayPreview = {props};\n', encoding='utf-8')

    def test_night_switch_is_cut_at_the_first_street_frame(self):
        shots = [
            dict(first=0, last=6),
            dict(first=6, last=12, night=True),
            dict(first=12, last=18, model='local.glb', night=False),
            dict(first=18, last=28, night=True),
            dict(first=28, last=33, night=False),
            dict(first=33, last=41, night=True),
        ]
        track = [[i, [], []] for i in (6, 11, 18, 27, 28, 30, 32, 33, 40)]
        self.assertEqual(
            city_blender.light_keys(shots, track),
            {7: True, 28: True, 29: False, 33: False, 34: True},
        )
        self.assertEqual(city_blender.light_keys([], track), {7: False})

    def test_scale_from_preview_or_legacy_coordinates(self):
        stops = [
            dict(lon=0, lat=0, mapPoint=[0, 0]),
            dict(lon=0, lat=.01, mapPoint=[0, 111.32]),
        ]
        self.assertAlmostEqual(city_blender.scene_scale(self.root, stops), 10)
        self.timeline(metric=True)
        self.assertEqual(city_blender.scene_scale(self.root, stops), 1)
        self.timeline(metric=False, metresPerUnit=2.5)
        self.assertEqual(city_blender.scene_scale(self.root, stops), 2.5)
        for wrong in (True, 0, -1, '10', None, float('inf')):
            self.timeline(metresPerUnit=wrong)
            with self.assertRaisesRegex(ValueError, 'metresPerUnit'):
                city_blender.scene_scale(self.root, stops)

    def test_scale_source_must_still_match_frozen_preview(self):
        self.timeline(metresPerUnit=10)
        for filename in ('城市模型.glb', '运镜.json', '镜头节奏.json'):
            (self.root / filename).write_bytes(b'example')
        hashes = {p.name: file_hash(p) for p in self.root.iterdir()}
        (self.root / 'city-edition.json').write_text(json.dumps(dict(hashes=hashes)))
        self.timeline(metresPerUnit=1)
        with self.assertRaisesRegex(ValueError, 'timeline.js'):
            city_blender.export(self.root, self.root / 'edit.blend', required=False)

    def test_samples_are_explicit_non_overwriting_and_zero_based(self):
        blend = self.root / 'edit.blend'
        blend.touch()
        out = self.root / 'check'
        args = ['check', str(blend), '--output-dir', str(out), '--frames']
        opts = city_blender.check_options(args + ['0', '75'])
        self.assertEqual(opts.files, [out / 'frame-000000.png', out / 'frame-000075.png'])
        self.assertFalse(out.exists())
        for bad in (['-1'], ['1', '1'], ['0', '--threads', '0'], ['0', '--samples', '-2']):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                city_blender.check_options(args + bad)
        out.mkdir()
        opts.files[1].touch()
        with self.assertRaises(FileExistsError):
            city_blender.check_options(args + ['0', '75'])
        self.assertFalse(opts.files[0].exists())

    def test_auto_samples_use_real_frames_and_ignore_discontinuities(self):
        shots = [dict(first=0, last=3), dict(first=3, last=8, night=True), dict(first=8, last=9)]
        track = [[n, p, [0, 0, 0]] for n, p in (
            (0, [0, 8, 0]), (1, [1, 1, 0]), (3, [-10, 0, 0]), (4, [-2, 0, 0]),
            (7, [5, 0, 0]), (8, [0, 1, 0]),
        )]
        self.assertEqual(city_blender.audit_frames(shots, track),
                         {'日景近处': 8, '夜景近处': 4, '最高俯瞰': 0, '视线转动最快': 1})
        blend = self.root / 'city.blend'
        blend.touch()
        (self.root / '运镜.json').write_text(json.dumps(dict(cameras=track)))
        (self.root / '镜头节奏.json').write_text(json.dumps(dict(shots=shots)))
        opts = city_blender.check_options(['check', str(blend), '--output-dir', str(self.root)])
        self.assertEqual(opts.frames, [0, 1, 4, 8])
        with self.assertRaisesRegex(ValueError, '没有可检查'):
            city_blender.audit_frames(shots, [])
        with self.assertRaisesRegex(ValueError, '视线无效'):
            city_blender.audit_frames(shots, [[0, [0, 0, 0], [0, 0, 0]]])
        with self.assertRaisesRegex(ValueError, '不在本版镜头'):
            city_blender.audit_frames(shots, [[10, [1, 0, 0], [0, 0, 0]]])

    def test_external_check_disables_autoexec_and_requires_an_actual_image(self):
        blend = self.root / 'edit.blend'
        blend.touch()
        args = ['check', str(blend), '--output-dir', str(self.root), '--frames', '1']
        with (
            patch.object(city_blender, 'executable', return_value='blender'),
            patch.object(city_blender.subprocess, 'run') as run,
            self.assertRaisesRegex(RuntimeError, '未生成'),
        ):
            city_blender.check(args)
        command = run.call_args.args[0]
        self.assertIn('--disable-autoexec', command)
        self.assertIn('--background', command)
        self.assertEqual(command[command.index('--threads') + 1], '4')


if __name__ == '__main__':
    unittest.main()
