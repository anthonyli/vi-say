# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Publish completed offline previews as numbered snapshots with one copy per asset."""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile


def publish(ready, root):
    ready, root = Path(ready).resolve(), Path(root).resolve()
    if not (ready / 'index.html').is_file():
        raise ValueError('Missing preview index.html')
    root.mkdir(parents=True, exist_ok=True)
    if root.is_relative_to(ready) or ready == root:
        raise ValueError('Preview staging and destination must be separate')
    with (root / '.versions.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        latest = root / 'latest'
        if latest.exists() and not latest.is_symlink():
            raise FileExistsError(latest)
        numbers = [int(p.name[1:]) for p in root.iterdir() if re.fullmatch(r'v[1-9]\d*', p.name)]
        lock.seek(0)
        previous = int(lock.read().strip() or 0)
        serial = max([previous, *numbers]) + 1
        version = root / f'v{serial}'
        with tempfile.TemporaryDirectory(dir=root, prefix='.publish-') as temp:
            stage = Path(temp) / 'version'
            stage.mkdir()
            pool = root / '.assets'
            pool.mkdir(exist_ok=True)
            for source in ready.rglob('*'):
                dest = stage / source.relative_to(ready)
                if source.is_symlink():
                    raise ValueError(f'Unresolved preview link: {source}')
                if source.is_dir():
                    dest.mkdir(exist_ok=True)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with source.open('rb') as src:
                    digest = hashlib.sha256()
                    for block in iter(lambda: src.read(1024 * 1024), b''):
                        digest.update(block)
                    blob = pool / digest.hexdigest()
                    if not blob.exists():
                        # Only new bytes are copied to storage. Pool inodes are independent
                        # of editable project files, and shared links are read-only.
                        candidate = Path(temp) / 'asset'
                        src.seek(0)
                        with candidate.open('wb') as dst:
                            shutil.copyfileobj(src, dst, 1024 * 1024)
                        candidate.chmod(0o444)
                        candidate.rename(blob)
                os.link(blob, dest)
            stage.rename(version)
            # Old unversioned files are left intact. New roots also support the old flat URLs.
            for item in version.iterdir():
                alias = root / item.name
                if not os.path.lexists(alias) and item.name not in ('latest',):
                    alias.symlink_to(Path('latest') / item.name)
            pointer = Path(temp) / 'latest'
            pointer.symlink_to(version.name)
            pointer.replace(latest)
            lock.seek(0)
            lock.truncate()
            lock.write(str(serial))
            lock.flush()
            os.fsync(lock.fileno())
            # Versions removed by the author no longer need cache-only blobs.
            for blob in pool.iterdir():
                if re.fullmatch(r'[a-f0-9]{64}', blob.name) and blob.stat().st_nlink == 1:
                    blob.unlink()
        return version / 'index.html'


if __name__ == '__main__':
    import sys
    print(publish(*sys.argv[1:]))
