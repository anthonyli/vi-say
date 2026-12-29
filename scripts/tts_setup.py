#!/usr/bin/env python3
# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Report the project's local TTS choice for the agent. Never install or select a voice."""
import argparse
import json
from pathlib import Path
import platform
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from system_voice import system_available, validate_system_config


MODELS = {
    "neutts-mini": ("NeuTTS-Mini-1", "NeuTTS Mini 1（含声音克隆约 128 MB）"),
    "mlx": ("Qwen3-TTS-12Hz-1.7B-Base-4bit", "千问 Qwen3-TTS 1.7B 4-bit（约 2.33 GB）"),
    "qwen-pytorch-cpu": ("Qwen3-TTS-12Hz-0.6B-Base", "千问 Qwen3-TTS 0.6B CPU（约 2.51 GB）"),
}


def system_choice():
    if system_available():
        return {"action": "reuse", "engine": "system-default"}
    return {"action": "repair", "engine": "system-default",
            "reason": "本机没有可用的系统朗读导出命令，请检查已有语音设置。"}


def model_available(model, engine):
    from local_voice import require_file, validate_model
    try:
        validate_model(model, engine)
        if engine in ("mlx", "qwen-pytorch-cpu"):
            require_file(model / "speech_tokenizer/model.safetensors", "Qwen speech tokenizer")
        return True
    except (ValueError, OSError):
        return False


def inspect_setup(root, *, no_download=False):
    system, arch = platform.system(), platform.machine().lower()
    engines = ["neutts-mini"]
    if system == "Darwin" and arch == "arm64":
        engines.append("mlx")
    elif system == "Linux" and arch in ("x86_64", "amd64"):
        engines.append("qwen-pytorch-cpu")
    elif not (system == "Linux" and arch in ("aarch64", "arm64")):
        engines = []

    private = Path(root) / "private"
    voices = private / "voice"
    try:
        # local_voice uses POSIX locking. Never bypass a pinned voice on an unsupported host.
        if engines:
            from local_voice import default_voice_config, local_path
            config = default_voice_config(voices)
        else:
            fixed = voices / "fixed-voice.json"
            if fixed.exists() or fixed.is_symlink():
                return {"action": "repair", "reason": "请在支持的环境中检查固定音色，Windows 可使用 WSL。"}
            config = voices / "voice-preferences.json"
        if config.exists() or config.is_symlink():
            data = json.loads(config.read_text(encoding="utf-8"))
            engine = data.get("engine", "mlx")
            if data.get("backend", "local") != "local":
                raise ValueError("Unsupported backend")
            if engine == "system-default":
                validate_system_config(data)
                return system_choice()
            if engine not in MODELS:
                raise ValueError("Unsupported engine")
            if engine not in engines:
                return {"action": "repair", "engine": engine, "reason": "当前平台与已选模型的运行环境不匹配。"}
            model = local_path(data["preferred_voice"]["model"], config.resolve().parent, "model")
            if not model_available(model, engine):
                return {"action": "repair", "engine": engine, "reason": "已选模型缺失或不完整，请先修复。"}
            return {"action": "reuse", "engine": engine}
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        # Do not echo private paths, selected voice IDs or malformed configuration values.
        return {"action": "repair", "reason": "请先修复固定音色记录或本地配音配置。"}

    if no_download:
        return system_choice()
    choices = []
    for engine in engines:
        directory, label = MODELS[engine]
        choices.append({"engine": engine, "label": label,
                        "available": model_available(private / "models" / directory, engine)})
    choices.append({"engine": "system-default", "label": "不下载，使用系统默认语音", "available": system_available()})
    result = {"action": "ask", "default": choices[0]["engine"], "choices": choices}
    if not engines:
        result["reason"] = "当前环境未验证本地克隆模型，Windows 可使用 WSL。"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-download", action="store_true", help="Use the existing choice or system default.")
    args = parser.parse_args()
    print(json.dumps(inspect_setup(Path.cwd(), no_download=args.no_download),
                     ensure_ascii=sys.stdout.encoding.lower() != "utf-8"))
