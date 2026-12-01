import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from scripts.audit_speech_pauses import audit, repair_selected_pauses

class PauseTests(unittest.TestCase):
    def test_listening_page_includes_requested_word_and_context_without_silence(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src = root/'final mix.wav'
            page = root/'review'/'试听.html'
            report = root/'pauses.json'
            with wave.open(str(src), 'wb') as wav:
                wav.setparams((1, 2, 1000, 0, 'NONE', 'not compressed'))
                wav.writeframes(array('h', [3000]*8000).tobytes())
            cmd = [sys.executable, str(Path(__file__).resolve().parents[1]/'audit_speech_pauses.py'),
                   str(src), '--output', str(report), '--listen-html', str(page), '--at', '4']
            subprocess.run(cmd, check=True, capture_output=True)
            html = page.read_text()
            self.assertIn('../final%20mix.wav', html)
            self.assertIn('data-start="1.800" data-end="6.200"', html)
            self.assertFalse(json.loads(report.read_text())['quality_assessed'])
            before = src.read_bytes()
            self.assertNotEqual(subprocess.run([*cmd, '--listen-html', str(src)], capture_output=True).returncode, 0)
            self.assertEqual(src.read_bytes(), before)

    def test_selected_silence_preserves_speech(self):
        with tempfile.TemporaryDirectory() as folder:
            src=Path(folder)/'source.wav';dst=Path(folder)/'fixed.wav'
            samples=array('h',[3000]*1000+[0]*800+[3000]*1000)
            with wave.open(str(src),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(1000);w.writeframes(samples.tobytes())
            r=audit(src,[1.4]);self.assertEqual(len(r['pauses']),1)
            self.assertTrue(r['pauses'][0]['near_segment_join'])
            m=repair_selected_pauses(src,dst,r,[dict(index=0,keep_seconds=.3,reason='test gap')])
            self.assertAlmostEqual(m['output_duration'],2.3)
            with wave.open(str(dst)) as w:actual=array('h',w.readframes(w.getnframes()))
            self.assertEqual(actual,array('h',[3000]*1000+[0]*300+[3000]*1000))
            with self.assertRaises(ValueError):repair_selected_pauses(src,dst,r,[])
            r['audio_sha256']='stale'
            with self.assertRaises(ValueError):repair_selected_pauses(src,Path(folder)/'bad.wav',r,[])

if __name__=='__main__':unittest.main()
