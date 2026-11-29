# Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
"""Publish completed offline previews as numbered snapshots with one copy per asset."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
from urllib.parse import quote
import tempfile


def file_hash(path):
    with path.open('rb') as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
        return digest.hexdigest()


def shared_media_target(media, root, temporary):
    """Return the common directory, or a symlink-only view for conflicting names."""
    shared = root / '共享资源'
    shared.mkdir(exist_ok=True)
    if shared.is_symlink():
        raise ValueError(f'Expected a real shared media directory: {shared}')
    bindings = {}
    conflicts = False
    for source in sorted(media.rglob('*')):
        if source.is_symlink():
            raise ValueError(f'Unresolved media link: {source}')
        if source.is_dir():
            continue
        name = source.relative_to(media)
        dest = shared / name
        # The first published meaning of every URL is immutable. A later edition
        # can reuse the name for different bytes without changing earlier URLs.
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.link(source, dest)
        except (FileExistsError, NotADirectoryError):
            if not dest.is_file() or not (source.samefile(dest) or file_hash(source) == file_hash(dest)):
                digest = file_hash(source)
                dest = shared / '.variants' / digest / name.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    os.link(source, dest)
                elif file_hash(dest) != digest:
                    raise ValueError(f'Changed shared media: {dest}')
                conflicts = True
        bindings[name.as_posix()] = dest.relative_to(root).as_posix()

    if not conflicts:
        return shared
    key = hashlib.sha256(json.dumps(bindings, sort_keys=True).encode()).hexdigest()
    index = root / '.media-views' / key
    if not index.is_dir():
        index.parent.mkdir(exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=temporary))
        for name, relative in bindings.items():
            link = stage / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(os.path.relpath(root / relative, (index / name).parent))
        stage.rename(index)
    return index


def migrate_media(root):
    """Consolidate an existing project's snapshots without rebuilding their contents."""
    root = Path(root).resolve(strict=True)
    with (root / '.versions.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        versions = sorted((p for p in root.iterdir() if re.fullmatch(r'v[1-9]\d*', p.name)),
                          key=lambda p: int(p.name[1:]))
        for version in versions:
            media = version / 'media'
            backup = version / '.media-before-sharing'
            # Resume an interrupted directory-to-link conversion.
            if backup.is_dir() and not os.path.lexists(media):
                backup.rename(media)
            if not media.is_dir():
                continue
            if media.is_symlink() and not backup.exists():
                continue
            original = backup if backup.exists() else media
            with tempfile.TemporaryDirectory(dir=root, prefix='.share-') as temp:
                target = shared_media_target(original, root, temp)
                for source in original.rglob('*'):
                    if source.is_file():
                        dest = target / source.relative_to(original)
                        if source.stat().st_size != dest.stat().st_size or file_hash(source) != file_hash(dest):
                            raise ValueError(f'Media verification failed: {source}')
                if not media.is_symlink():
                    media.rename(backup)
                    try:
                        media.symlink_to(os.path.relpath(target, version), target_is_directory=True)
                    except BaseException:
                        backup.rename(media)
                        raise
                if media.resolve() != target:
                    raise ValueError(f'Unexpected shared media link: {media}')
                shutil.rmtree(backup)
    return root / '共享资源'


def organize_city_files(root, version, temporary):
    """Keep the current city's browsing shortcuts separate from frozen version files."""
    groups = {
        '播放与试听': ('城市全景.html', '地名逐句试听.html'),
        '字幕与文稿': ('口播稿.md', '中英双语字幕.srt', '英文字幕.srt'),
        '资料与核对': ('前审说明.txt', '素材与资料来源.txt', '口播资料来源.md', '地形数据署名.md',
                    '城市前审核对.json', '镜头节奏.json'),
        '技术文件': ('city-composition.mjs', 'city-edition.json', 'player.js', 'timeline.js',
                   '城市模型.glb', 'media'),
    }

    def redirect_page(target):
        # Navigate to the actual edition so HTML resolves its own scripts, audio and images.
        url = quote(target, safe='/.-')
        return (f'<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                f'<meta http-equiv="refresh" content="0;url={url}">'
                f'<title>打开城市预览</title><a href="{url}">打开预览</a></html>\n')

    def redirect(dest, target, legacy_link=False):
        if os.path.lexists(dest):
            if not (legacy_link and dest.is_symlink() and os.readlink(dest) == 'latest/index.html'):
                return
        staged = Path(temporary) / 'redirect.html'
        staged.write_text(redirect_page(target), encoding='utf-8')
        staged.replace(dest)

    (root / '分享包').mkdir(exist_ok=True)
    redirect(root / 'index.html', 'latest/index.html', legacy_link=True)
    for group, names in groups.items():
        folder = root / '配套文件' / group
        for name in names:
            dest = folder / name
            target = os.path.relpath(root / 'latest' / name, folder)
            if not (version / name).exists():
                if dest.is_symlink() and os.readlink(dest) == target:
                    dest.unlink()
                elif name.endswith('.html') and not dest.is_symlink() and dest.is_file():
                    if dest.read_bytes() == redirect_page(target).encode('utf-8'):
                        dest.unlink()
                continue
            folder.mkdir(parents=True, exist_ok=True)
            if name.endswith('.html'):
                redirect(dest, target)
            elif not os.path.lexists(dest):
                dest.symlink_to(target)
            old = root / name
            if old.is_symlink() and os.readlink(old) == f'latest/{name}':
                old.unlink()
    # Keep the API pointer available while Finder shows the main index and version folders.
    latest = root / 'latest'
    if latest.is_symlink() and hasattr(os, 'lchflags'):
        os.lchflags(latest, latest.lstat().st_flags | stat.UF_HIDDEN)


def organize_city_preview(root):
    root = Path(root).resolve(strict=True)
    with (root / '.versions.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        version = (root / 'latest').resolve(strict=True)
        if version.parent != root or not re.fullmatch(r'v[1-9]\d*', version.name) or not (version / 'index.html').is_file():
            raise ValueError('请选择带编号版本的城市前审根目录')
        with tempfile.TemporaryDirectory(dir=root) as temporary:
            organize_city_files(root, version, temporary)


def publish(ready, root, *, city=False):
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
            media = stage / 'media'
            if media.is_dir():
                target = shared_media_target(media, root, temp)
                shutil.rmtree(media)
                media.symlink_to(os.path.relpath(target, version), target_is_directory=True)
            stage.rename(version)
            pointer = Path(temp) / 'latest'
            pointer.symlink_to(version.name)
            pointer.replace(latest)
            if city or (version / 'city-edition.json').is_file():
                organize_city_files(root, version, temp)
            else:
                for item in version.iterdir():
                    alias = root / item.name
                    if not os.path.lexists(alias) and item.name != 'latest':
                        alias.symlink_to(Path('latest') / item.name)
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
