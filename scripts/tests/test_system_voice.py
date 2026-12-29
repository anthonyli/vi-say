# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_voice
from select_voice import select_voice


SYSTEM = {"backend": "local", "engine": "system-default"}


def write_wav(path):
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x01\x00" * 2400)


class SystemVoiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.text = Path("spoken.txt")
        self.text.write_text("用默认语音朗读。", encoding="utf-8")
        self.config = Path("private/voice/voice-preferences.json")
        self.output = Path("work/narration.wav")

    def cli(self, *options, status=0):
        args = ["--text", str(self.text), "--output", str(self.output), *options]
        with patch("system_voice.reader", return_value="/usr/bin/say"), patch.dict(os.environ), \
                patch("system_voice.subprocess.run") as run, contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            run.side_effect = lambda cmd, **kw: write_wav(cmd[cmd.index("-o") + 1])
            result = local_voice.main(args)
        self.assertEqual(result, status, err.getvalue())
        if status or "--check-only" in options:
            run.assert_not_called()
            self.assertFalse(self.output.parent.exists())
        else:
            run.assert_called_once()
            cmd, = run.call_args.args
            self.assertEqual(cmd[0], "/usr/bin/say")
            self.assertEqual(cmd[cmd.index("-f") + 1], "-")
            self.assertNotIn("-v", cmd)
            self.assertNotIn(self.text.read_text(encoding="utf-8"), " ".join(cmd))
            self.assertEqual(run.call_args.kwargs["input"], self.text.read_bytes())
        return json.loads(out.getvalue()) if not status else None

    def test_no_download_checks_without_writing_then_uses_reader_without_a_profile(self):
        check = self.cli("--no-download", "--check-only")
        self.assertFalse(check["model_loaded"] or check["audio_generated"])
        self.assertEqual(list(Path.cwd().iterdir()), [self.text.resolve()])
        result = self.cli("--no-download")
        self.assertEqual(result["engine"], "system-default")
        self.assertEqual((result["voice_identity"], result["sampling"]), ({}, {}))
        self.assertEqual(local_voice.wav_info(self.output)["frames"], 2400)
        self.assertFalse(Path("private").exists())

    def test_saved_default_needs_no_flag_or_reference(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text(json.dumps(SYSTEM))
        self.assertEqual(self.cli()["engine"], "system-default")

    def test_no_download_never_bypasses_broken_or_mixed_profiles(self):
        self.config.parent.mkdir(parents=True)
        for content in ("{", json.dumps(dict(SYSTEM, reference_audio="sample.wav")),
                        json.dumps(dict(SYSTEM, voice_lock={}))):
            with self.subTest(content=content):
                self.config.write_text(content)
                self.cli("--no-download", status=1)
        self.config.unlink()
        self.config.symlink_to("missing.json")
        self.cli("--no-download", status=1)

    def test_no_download_reuses_existing_clone_and_respects_fixed_choice(self):
        profile = self.config.parent / "person"
        (profile / "model").mkdir(parents=True)
        (profile / "model/config.json").write_text("{}")
        (profile / "model/model.safetensors").write_bytes(b"fixture")
        write_wav(profile / "sample.wav")
        (profile / "sample.txt").write_text("sample")
        data = {"engine": "mlx", "preferred_voice": {"model": "model"},
                "reference_audio": "sample.wav", "reference_text_file": "sample.txt",
                "consent": {"authorized": False, "speaker": "self", "scope": "local_narration"}}
        config = profile / self.config.name
        self.config.symlink_to(config.relative_to(self.config.parent))
        config.write_text(json.dumps(data))
        self.cli("--no-download", "--check-only", status=1)
        data["consent"]["authorized"] = True
        config.write_text(json.dumps(data))
        self.assertEqual(self.cli("--no-download", "--check-only")["engine"], "mlx")
        select_voice(self.config.parent, self.config.parent / "fixed-voice.json", profile.name)
        self.config.unlink()
        self.config.write_text(json.dumps(SYSTEM))
        self.assertEqual(self.cli("--no-download", "--check-only")["engine"], "mlx")
        (profile / "sample.txt").write_text("changed")
        self.cli("--no-download", "--check-only", status=1)


if __name__ == "__main__":
    unittest.main()
