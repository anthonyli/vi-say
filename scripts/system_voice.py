# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Use the local reader's current default voice and rate without selecting a speaker."""
import os
import platform
import shutil
import subprocess


def validate_system_config(config):
    if (not isinstance(config, dict) or config.get("engine") != "system-default"
            or config.get("backend", "local") != "local" or set(config) - {"engine", "backend"}):
        raise ValueError("Use a separate system-default configuration without a voice profile")


def reader():
    if platform.system() == "Darwin" and os.access("/usr/bin/say", os.X_OK):
        return "/usr/bin/say"
    if platform.system() == "Linux":
        return shutil.which("espeak-ng") or shutil.which("espeak")
    return None


def system_available():
    return reader() is not None


def write_speech(text, destination):
    command = reader()
    if not command:
        raise RuntimeError("No local default speech reader is available")
    if command == "/usr/bin/say":
        args = ["--file-format=WAVE", "--data-format=LEI16@24000", "-o", str(destination), "-f", "-"]
    else:
        args = ["--stdin", "-w", str(destination)]
    # Narration stays off the process command line. Do not play through speakers.
    subprocess.run([command, *args], input=text.encode("utf-8"), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"reader": os.path.basename(command)}
