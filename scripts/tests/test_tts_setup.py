# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from select_voice import select_voice
from tts_setup import inspect_setup


class TtsSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.voices = self.root / "private/voice"
        self.models = self.root / "private/models"

    def check(self, system="Darwin", machine="arm64", *, available=False, no_download=False):
        with patch("platform.system", return_value=system), patch("platform.machine", return_value=machine), \
                patch("tts_setup.system_available", return_value=available):
            return inspect_setup(self.root, no_download=no_download)

    def model(self, directory, files):
        folder = self.models / directory
        for name in ("config.json", *files):
            file = folder / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"{}")
        return folder

    def test_fresh_project_offers_platform_choices_without_selecting_or_writing(self):
        for system, machine, engines in [
            ("Darwin", "arm64", ["neutts-mini", "mlx", "system-default"]),
            ("Linux", "x86_64", ["neutts-mini", "qwen-pytorch-cpu", "system-default"]),
            ("Linux", "aarch64", ["neutts-mini", "system-default"]),
            ("Windows", "AMD64", ["system-default"]),
            ("Darwin", "x86_64", ["system-default"]),
        ]:
            with self.subTest(system=system, machine=machine):
                result = self.check(system, machine)
                self.assertEqual(result["action"], "ask")
                self.assertEqual(result["default"], engines[0])
                self.assertEqual([c["engine"] for c in result["choices"]], engines)
                self.assertEqual(result["choices"][-1]["label"], "不下载，使用系统默认语音")
                self.assertFalse(any(c["available"] for c in result["choices"]))
        self.assertTrue(self.check(available=True)["choices"][-1]["available"])
        self.assertFalse(list(self.root.iterdir()))

    def test_no_download_reuses_system_without_selecting_downloaded_weights(self):
        self.model("Qwen3-TTS-12Hz-1.7B-Base-4bit", ["model.safetensors", "speech_tokenizer/model.safetensors"])
        self.assertEqual(self.check(no_download=True, available=True), {"action": "reuse", "engine": "system-default"})
        failed = self.check(no_download=True)
        self.assertEqual((failed["action"], failed["engine"]), ("repair", "system-default"))
        self.assertFalse(self.voices.exists())

    def test_saved_system_choice_needs_no_reference_and_must_not_mix_clone_settings(self):
        self.voices.mkdir(parents=True)
        config = self.voices / "voice-preferences.json"
        data = {"engine": "system-default", "backend": "local"}
        config.write_text(json.dumps(data))
        self.assertEqual(self.check(available=True), {"action": "reuse", "engine": "system-default"})
        self.assertEqual(self.check()["action"], "repair")
        config.write_text(json.dumps({**data, "reference_audio": "someone.wav"}))
        self.assertEqual(self.check(available=True)["action"], "repair")

    def test_downloaded_weights_are_options_and_cloning_needs_the_encoder(self):
        folder = self.model("NeuTTS-Mini-1", ["neutts-backbone-q8_0.gguf", "neutts-decoder-q8_0.gguf"])
        self.model("Qwen3-TTS-12Hz-1.7B-Base-4bit", ["model.safetensors", "speech_tokenizer/model.safetensors"])
        self.assertEqual([c["available"] for c in self.check()["choices"][:-1]], [False, True])
        (folder / "neutts-voice-encoder-q8_0.gguf").write_bytes(b"encoder")
        result = self.check()
        self.assertEqual(result["action"], "ask")
        self.assertTrue(result["choices"][0]["available"])
        (self.models / "Qwen3-TTS-12Hz-1.7B-Base-4bit/speech_tokenizer/model.safetensors").unlink()
        self.assertFalse(self.check()["choices"][1]["available"])

    def test_linux_cpu_uses_its_own_weights_and_windows_skips_posix_imports(self):
        self.model("Qwen3-TTS-12Hz-0.6B-Base", ["model.safetensors", "speech_tokenizer/model.safetensors"])
        self.assertTrue(self.check("Linux", "x86_64")["choices"][1]["available"])
        self.assertFalse(self.check("Darwin", "arm64")["choices"][1]["available"])
        with patch.dict(sys.modules, {"local_voice": None}):
            self.assertEqual(self.check("Windows", "AMD64")["default"], "system-default")
            self.assertEqual(self.check("Windows", "AMD64", no_download=True)["action"], "repair")

    def test_fixed_overrides_legacy_and_broken_pin_never_falls_back(self):
        profile = self.voices / "person"
        profile.mkdir(parents=True)
        self.model("shared", ["model.safetensors", "speech_tokenizer/model.safetensors"])
        legacy = {"preferred_voice": {"model": "../models/shared"}}
        (self.voices / "voice-preferences.json").write_text(json.dumps(legacy))
        self.assertEqual(self.check(), {"action": "reuse", "engine": "mlx"})
        self.assertEqual(self.check("Linux", "x86_64")["action"], "repair")
        self.model("mini", [f"neutts-{k}-q8_0.gguf" for k in ("backbone", "decoder", "voice-encoder")])
        (profile / "sample.wav").write_bytes(b"sample")
        (profile / "sample.txt").write_text("private transcript")
        config = {"engine": "neutts-mini", "preferred_voice": {"model": "../../models/mini"},
                  "reference_audio": "sample.wav", "reference_text_file": "sample.txt",
                  "consent": {"speaker": "self", "scope": "local_narration", "authorized": True}}
        (profile / "voice-preferences.json").write_text(json.dumps(config))
        select_voice(self.voices, self.voices / "fixed-voice.json", "person")
        self.assertEqual(self.check(), {"action": "reuse", "engine": "neutts-mini"})
        self.assertEqual(self.check(no_download=True, available=True), {"action": "reuse", "engine": "neutts-mini"})
        (profile / "sample.txt").write_text("changed transcript")
        self.assertEqual(self.check()["action"], "repair")
        self.assertEqual(self.check(no_download=True, available=True)["action"], "repair")

    def test_missing_model_and_invalid_settings_never_leak_private_values(self):
        self.voices.mkdir(parents=True)
        config = self.voices / "voice-preferences.json"
        config.write_text(json.dumps({"preferred_voice": {"model": "../secret-model"}}))
        result = self.check()
        self.assertEqual((result["action"], result["engine"]), ("repair", "mlx"))
        self.assertNotIn("secret", str(result))
        for content in ('{"engine":"secret"}', "secret", '[]'):
            config.write_text(content)
            result = self.check()
            self.assertEqual(result["action"], "repair")
            self.assertNotIn("secret", str(result))

    def test_cli_only_uses_standard_library_and_the_production_working_directory(self):
        run = subprocess.run([sys.executable, "-S", str(SCRIPTS / "tts_setup.py")], cwd=self.root,
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
        setup = json.loads(run.stdout)
        self.assertEqual(setup["action"], "ask")
        explicit = subprocess.run([*run.args, "--no-download"], cwd=self.root, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, check=True)
        resolved = json.loads(explicit.stdout)
        self.assertEqual(resolved["engine"], "system-default")
        self.assertEqual(resolved["action"], "reuse" if setup["choices"][-1]["available"] else "repair")
        self.assertFalse(list(self.root.iterdir()))


if __name__ == "__main__":
    unittest.main()
