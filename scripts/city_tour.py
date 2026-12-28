# SPDX-License-Identifier: Apache-2.0
"""Publish a checked interactive tour ahead of a long film bake."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from preview_versions import file_hash

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
PLAYER = ASSETS / 'city-story'
STAMP = '.city-tour.json'


def inputs(data, media):
    """Hash the timeline, camera, geometry and viewer. Never trust paths alone."""
    sources = [p for p in PLAYER.iterdir() if p.suffix in {'.mjs', '.js', '.html'}]
    sources.append(ASSETS / 'remotion/package-lock.json')
    digests = [file_hash(data), *[file_hash(p) for p in sorted(sources)]]
    total = 0
    for path, key in media:
        if key == 'terrain-texture' or key.endswith('.glb'):
            digests.append(file_hash(Path(path)))
            total += Path(path).stat().st_size
    return hashlib.sha256(''.join(digests).encode()).hexdigest(), total


def files(root):
    return {p.relative_to(root).as_posix(): file_hash(p) for p in root.rglob('*')
            if p.is_file() and p.name != STAMP and not p.is_symlink()}


def reusable(target, signature):
    if target.is_symlink() or not (target / STAMP).is_file():
        return False
    try:
        stamp = json.loads((target / STAMP).read_text(encoding='utf-8'))
        return (isinstance(stamp, dict) and stamp.get('input') == signature
                and isinstance(stamp.get('files'), dict) and 'index.html' in stamp['files']
                and stamp['files'] == files(target))
    except (ValueError, OSError):
        return False


def build_tour(data, media, base, requested=None):
    signature, total = inputs(data, media)
    target = requested or base / '互动试逛'
    version = 1
    while os.path.lexists(target):
        if requested is not None:
            raise ValueError('请为互动试逛指定新目录')
        if reusable(target, signature):
            return target / 'index.html'
        version += 1
        target = base / f'互动试逛-{version}'
    target.parent.mkdir(parents=True, exist_ok=True)
    # Inputs, base64 offline copies and space for the generated city mesh.
    estimate = (total * 7 + 2) // 3 + 256 * 1024**2
    if shutil.disk_usage(target.parent).free < estimate:
        raise ValueError(f'互动试逛空间不足，模型和暂存预计需 {estimate / 1024**2:.0f} MiB，请检查 {target.parent}')
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.tour-') as tmp:
        ready = Path(tmp) / 'review'
        subprocess.run(['node', str(PLAYER / 'build-tour.mjs'), str(data), str(ready)], check=True)
        if not (ready/'index.html').is_file() or os.path.lexists(target):
            raise ValueError('互动试逛未生成或目标已存在')
        stamp = dict(input=signature, files=files(ready))
        (ready / STAMP).write_text(json.dumps(stamp), encoding='utf-8')
        ready.rename(target)
    return target / 'index.html'
