# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0

import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import local_voice_segments as s
class ParagraphTests(unittest.TestCase):
    def test_semantic_blank_lines(self):
        self.assertEqual(s.split_paragraphs('一整段。\n\n第二段。'), ['一整段。','第二段。'])
    def test_empty_and_oversize_rejected(self):
        for text in ['', '中'*121]:
            with self.assertRaises(ValueError):s.split_paragraphs(text)

    def test_resume_rejects_old_tail_before_loading_model_and_preserves_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            reference = dest / 'ref.wav'
            reference.write_bytes(b'synthetic reference')
            plan = SimpleNamespace(engine='qwen-pytorch-cpu', text='第一段。', model=dest,
                                   reference_text='测试', language='Chinese', reference_audio=reference)
            with wave.open(str(dest / '01.wav'), 'wb') as f:
                f.setparams((1, 2, 8000, 0, 'NONE', ''))
                f.writeframes(bytes(1600))
            (dest / '01.json').write_text(json.dumps({'fingerprint': s.fingerprint(plan, plan.text)}))
            args = ['segments', '--config', 'fixture', '--text', 'text', '--output-dir', tmp, '--resume']
            with patch.object(sys, 'argv', args), patch.object(s, 'prepare_plan', return_value=plan), \
                    patch.object(s, 'load_cpu_backend') as load, patch.dict(os.environ):
                for filename in ('02.wav', '02.json', '100.wav'):
                    with self.subTest(filename=filename):
                        old = dest / filename
                        old.write_bytes(b'preserve')
                        with self.assertRaisesRegex(ValueError, 'new directory'):
                            s.main()
                        self.assertEqual(old.read_bytes(), b'preserve')
                        self.assertFalse((dest / '.generation.lock').exists())
                        old.unlink()
                # The unchanged, complete cache can be reused without a synthesis backend.
                s.main()
                load.assert_not_called()
                # An interrupted run resumes at the first missing paragraph.
                pending = s.pending_segments(dest, plan, [plan.text, '第二段。'], True)
                self.assertEqual([item[:2] for item in pending], [(2, '第二段。')])
                with self.assertRaisesRegex(ValueError, 'input changed'):
                    s.pending_segments(dest, plan, ['改写第一段。'], True)
                (dest / '01.json').unlink()
                with self.assertRaisesRegex(FileExistsError, 'incomplete segment'):
                    s.pending_segments(dest, plan, [plan.text], True)

if __name__=='__main__': unittest.main()
